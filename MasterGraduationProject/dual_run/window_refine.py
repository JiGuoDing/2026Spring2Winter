"""Optional midpoint when the first two feasible pilot levels bracket the band."""
import window_db as w

if __name__=='__main__':
    w.SIZES=(*w.SIZES,20)
    w.pilot(20)
