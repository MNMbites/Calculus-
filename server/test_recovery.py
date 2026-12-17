import unittest
from backtest_recovery import features, weakening, replay_recovery
from backtest import replay

def bars(k,n):
    return [dict(time=i*k,open=100+i,close=101+i,high=102+i,low=99+i) for i in range(n)]

class RecoveryTests(unittest.TestCase):
    def test_baseline_parity(self):
        data=[bars(900,100),bars(3600,25),bars(14400,7)]
        args=(0,90000,10000,1,.3,.1,0,0,10,16)
        self.assertEqual(replay(data,*args),replay_recovery(data,[],*args,'A',3,.35))
    def test_weakening(self):
        rows=[dict(close=x) for x in (100,104,108,111,112)]
        self.assertTrue(weakening(rows,1,True))
        self.assertFalse(weakening(rows,-1,True))
    def test_ma(self):
        self.assertTrue(features(bars(900,100),1))
        self.assertFalse(features(bars(900,100),-1))
        self.assertFalse(features(bars(900,20),1))
    def test_empty_models(self):
        for m in 'FGHIJK':
            metrics,trades=replay_recovery([[],[],[]],[[],[]],0,900,10000,1,.3,.1,0,0,10,16,m,3,.35)
            self.assertEqual(metrics['net_profit'],0)
            self.assertEqual(trades,[])
if __name__=='__main__':unittest.main()
