
p2=open("nanjing-3d-tour/build/app.part2.js",encoding="utf-8").read()
needle="'detailIndex','toast','compassNeedle'"
repl="'detailIndex','toast','compassNeedle','ovIntro','ovDays','ovFood','ovReservations','ovSeason'"
if needle not in p2: raise SystemExit("needle missing")
p2=p2.replace(needle,repl,1)
open("nanjing-3d-tour/build/app.part2.js","w",encoding="utf-8").write(p2)
print("patched part2")
