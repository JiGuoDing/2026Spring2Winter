"""Only recover a fully verified batch after its primary writer exits. Reuse any existing signed-off files."""
from extend_bodies import *
import psutil
def main():
    pid=int(sys.argv[1])
    stamp=R/'xml156_months18_storage.json'
    for _ in range(480):
        if stamp.exists():return
        if not psutil.pid_exists(pid):break
        time.sleep(15)
    else:raise TimeoutError('prior worker')
    if stamp.exists():return
    for i in range(133,157):verify(i)
    # The previous batch may have stopped during a catalog transfer.
    sys.argv.append('--run')
    for attempt in range(6):
        try:
            run(133)
            assert len(read(stamp))==3
            return
        except subprocess.CalledProcessError as err:
            if err.returncode!=255 or attempt==5:raise
            time.sleep(30)
if __name__=='__main__':main()
