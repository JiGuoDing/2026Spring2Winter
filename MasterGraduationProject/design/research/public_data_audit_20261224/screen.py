"""Model-coded routing from 200 sampled discussion sections, not human labels."""
from collect import *
from collections import Counter
groups={
'event_history': '109 110 117 119 126 140 153 214 217 243 246 257 307 317 339 347 411 412 416 419 426 503 527 552 615 621 626 630 634 637 639 640 715 726',
'body_revision': '002 114 134 145 146 149 227 244 302 303 311 340 344 420 435 507 511 521 535 538 607 613 636 641 725',
'derived_relations': '001 101 104 107 111 124 125 130 133 139 141 142 150 156 201 210 212 215 221 225 235 242 254 256 301 306 308 315 331 332 336 408 414 415 423 425 428 501 502 514 516 518 528 531 533 537 544 548 605 612 617 618 619 622 702 712 713',
'extra_sources': '102 103 106 131 132 135 148 204 206 224 231 232 241 249 250 251 309 310 324 327 329 333 334 345 348 401 402 404 421 430 434 509 510 513 517 519 525 539 540 541 543 611 620 623 624 629 631 638 709 710 711 722 723 724 727',
'needs_review': '116 136 202 208 209 219 230 233 252 253 319 326 342 343 405 422 433 437 440 522 529 610 635 642 643 701 707 716 721'}
d=[x for x in csv.DictReader(open('community.csv',encoding='utf-8-sig')) if x['sample']=='1']
codes={k:g for g,v in groups.items() for k in v.split()}
# Reconcile routing after the closer case review. Use only the main dependency.
for i in ['109','119','303','630','715','002']:codes[i]='extra_sources'
codes['114']='event_history'
codes['107']='body_revision'
print('missing',set(i['section'] for i in d)-set(codes),'extra',set(codes)-set(i['section'] for i in d))
assert len(d)==len(codes)==sum(len(v.split()) for v in groups.values())
for x in d:x['route']=codes[x['section']]
write('sample200.csv',d)
print(Counter(x['route'] for x in d),sum(int(x['links'])>0 for x in d))

