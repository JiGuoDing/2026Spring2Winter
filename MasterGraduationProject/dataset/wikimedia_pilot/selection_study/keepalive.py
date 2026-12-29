"""Connection keepalive for slow weight loads; only affects child SSH processes of this launch."""
import subprocess,sys
from run import run,ROOT
from extension import run_extension
base=subprocess.Popen
def launch(argv,*args,**kw):
    if isinstance(argv,list) and argv[0]=='ssh':
        argv=['ssh','-o','ServerAliveInterval=10','-o','ServerAliveCountMax=8']+argv[1:]
    return base(argv,*args,**kw)
if __name__=='__main__':
    subprocess.Popen=launch
    model,dest,cards=sys.argv[1:4]
    if len(sys.argv)>4:run_extension(model,dest,cards.split(','))
    else:run(model,ROOT/dest,cards.split(','))
