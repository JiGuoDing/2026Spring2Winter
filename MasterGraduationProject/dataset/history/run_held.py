"""Only consume closed inputs. Re-read immutable server receipts after SSH loss."""
from run_evidence import *
import time
def retry(kind,label,n):
    for i in range(5):
        try:return run(kind,label,n)
        except subprocess.CalledProcessError as err:
            # The Windows client can also report -1 as an unsigned DWORD.
            # Never auto-retry a server-side assertion (exit status 1).
            if err.returncode not in (255,4294967295) or i==4:raise
            print(now(),'SSH interrupted for',label,flush=True)
            time.sleep(90)
def main():
    required=[P/'logs'/('gpu04_'+key+'.json') for key in ('held_extra','held_december')]+[R/'bodyMatch72.json']
    for _ in range(240):
        if all(f.exists() for f in required):break
        time.sleep(15)
    else:raise TimeoutError('waiting for pinned inputs')
    retry('held','heldIdentity72',72)
    retry('scope','scope72',72)
if __name__=='__main__':main()
