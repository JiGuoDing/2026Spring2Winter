"""GDSF for serialized observable results, with no shared document chunks."""
import heapq
if __name__ != "__main__":
    from cachebench.core import Pool, check


class Priority(Pool):
    def __init__(self, limit, policy, cal):
        super().__init__(limit)
        check(policy in ("gdsf", "avoided"), "policy")
        self.policy, self.cal = policy, cal
        self.age = 0.
        self.serial = 0
        self.rank, self.freq, self.path = {}, {}, {}
        self.heap = []

    def cost(self, path):
        base = self.cal
        adjusted = self.policy == "avoided"
        if isinstance(path, str):
            if not adjusted:
                return base["median"]
            return base["by_tool"].get(path, base)["mean"]
        field = "mean" if adjusted else "median"
        return sum(base["by_tool"].get(tool, base)[field] for tool, key in path
                   if not adjusted or key not in self.data)

    def push(self, key, score):
        self.serial += 1
        entry = (score, self.serial, key)
        self.rank[key] = entry
        heapq.heappush(self.heap, entry)
        if len(self.heap) > 3 * len(self.rank) + 64:
            self.heap = list(self.rank.values())
            heapq.heapify(self.heap)

    def drop(self, key, cause):
        super().drop(key, cause)
        del self.rank[key], self.path[key], self.freq[key]

    def get(self, key):
        if key in self.data:
            self.freq[key] += 1
            n = len(key) + len(self.data[key][0])
            self.push(key, self.age + self.freq[key]*self.cost(self.path[key])/n)
        return super().get(key)

    def put(self, key, blob, src, arrival, path):
        n = len(key) + len(blob)
        if n > self.limit:
            self.stats["oversize"] += 1
            return
        score = self.age + self.freq.get(key, 1)*self.cost(path)/n
        if key in self.data:
            check(self.data[key][0] == blob and self.path[key] == path, "refresh drift")
            self.data[key] = (blob, src)
            self.push(key, score)
            self.stats["refreshed"] += 1
            return
        need = n + self.size - self.limit
        selected = []
        while need > 0:
            while self.heap and self.rank.get(self.heap[0][-1]) is not self.heap[0]:
                heapq.heappop(self.heap)
            if not self.heap or self.heap[0][0] > score:
                for entry in selected:
                    heapq.heappush(self.heap, entry)
                self.stats["rejected"] += 1
                self.stats["rollback"] += int(bool(selected))
                return
            victim = heapq.heappop(self.heap)
            selected.append(victim)
            k = victim[-1]
            need -= len(k) + len(self.data[k][0])
        for priority, _, k in selected:
            check(self.age <= priority <= score, "aging")
            self.drop(k, "evicted")
            self.age = priority
        super().put(key, blob, src, arrival)
        self.freq[key] = 1
        self.path[key] = path
        self.push(key, score)
