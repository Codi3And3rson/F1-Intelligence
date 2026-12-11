"""Sequential full-covariance Gaussian rating model, fixed research-informed parameters.
Not a physical race simulator. Centered rank is a noisy proxy for performance.
"""
import numpy as np
from scipy.linalg import cho_factor,cho_solve
from dataclasses import dataclass

@dataclass(frozen=True)
class Config:
    driver_prior_var: float=.20
    team_prior_var: float=.40
    grid_prior_var: float=.20
    grid_prior_mean: float=.50
    observation_var: float=.35
    drift_var: float=.012
    season_retention: float=.85
    regime_retention: float=.35
    temperature: float=.30
    robust_clip: float=2.5

    def __post_init__(self):
        for name,value in self.__dict__.items():
            if type(value) not in (int,float) or not np.isfinite(value):
                raise ValueError(f'{name} must be a finite number')
            if name.endswith('retention'):
                if not 0<=value<=1:raise ValueError(f'{name} must be in [0, 1]')
            elif name=='drift_var':
                if value<0:raise ValueError('drift_var must be nonnegative')
            elif name!='grid_prior_mean' and value<=0:
                raise ValueError(f'{name} must be positive')

def validate_simulation(seed,samples):
    if type(seed)!=int or seed<0:raise ValueError('Seed must be a nonnegative integer')
    if type(samples)!=int or not 100<=samples<=1_000_000:
        raise ValueError('Samples must be an integer in [100, 1000000]')

class RatingModel:
    def __init__(self,cfg=Config()):
        self.cfg=cfg; self.ids={'grid':0}; self.mean=np.array([cfg.grid_prior_mean]); self.cov=np.array([[cfg.grid_prior_var]]); self.year=None; self.last_date=None; self.races=0; self.retire={};self.recent={}
    def _add(self,key,var):
        if key not in self.ids:
            n=len(self.mean); self.ids[key]=n; self.mean=np.r_[self.mean,0.]; new=np.zeros((n+1,n+1)); new[:n,:n]=self.cov;new[n,n]=var;self.cov=new
        return self.ids[key]
    def advance(self,year):
        if type(year)!=int or not 1<=year<=9999:raise ValueError('Invalid season year')
        if self.year is not None and year<self.year: raise ValueError('Cannot go backwards')
        if self.year==year:return
        for boundary in range(self.year+1,year+1) if self.year is not None else ():
            # Explicit coarse regime boundaries; not learned from future results.
            retention=self.cfg.regime_retention if boundary in (2017,2022,2026) else self.cfg.season_retention
            a=np.full(len(self.mean),retention);a[0]=1
            self.mean*=a;self.cov*=np.outer(a,a)
            for key,i in self.ids.items():
                if i: self.cov[i,i]+=(1-retention**2)*(self.cfg.driver_prior_var if key.startswith('d:') else self.cfg.team_prior_var)
            self.retire={k:(1+retention*(a-1),9+retention*(b-9)) for k,(a,b) in self.retire.items()}
            self.recent={k:retention*v for k,v in self.recent.items()}
        self.year=year
    def design(self,entries,use_grid=True):
        for e in entries:
            self._add('d:'+e.driver,self.cfg.driver_prior_var);self._add('t:'+e.team,self.cfg.team_prior_var)
        n=len(entries); H=np.zeros((n,len(self.mean)))
        for i,e in enumerate(entries):
            H[i,self.ids['d:'+e.driver]]=1;H[i,self.ids['t:'+e.team]]=1
            if use_grid and e.grid is not None:H[i,0]=1-2*(e.grid-1)/(n-1)
        return H-H.mean(axis=0)
    def predict(self,entries,use_grid=True):
        H=self.design(entries,use_grid);return H@self.mean,H@self.cov@H.T
    def update(self,race):
        if not race.usable():raise ValueError('Unusable race')
        if self.last_date is not None and race.date<=self.last_date:raise ValueError('Non-increasing observation date')
        self.advance(race.year); H=self.design(race.entries);n=len(race.entries)
        self.cov+=np.diag([.001]+[self.cfg.drift_var]*(len(self.mean)-1))
        mapping={(d,t):(i,flag) for d,t,i,_,flag in race.results}
        ranks=np.array([mapping[e.driver,e.team][0] for e in race.entries]); y=1-2*(ranks-1)/(n-1);y-=y.mean()
        residual=y-H@self.mean; base=H@self.cov@H.T; z=np.abs(residual)/np.sqrt(np.diag(base)+self.cfg.observation_var)
        weights=np.minimum(1,self.cfg.robust_clip/np.maximum(z,1e-12)); R=self.cfg.observation_var/weights
        CH=self.cov@H.T;fac=cho_factor(base+np.diag(R));self.mean+=CH@cho_solve(fac,residual)
        self.cov-=CH@cho_solve(fac,CH.T); self.cov=(self.cov+self.cov.T)/2
        for e,target in zip(race.entries,y):
            key=e.team;a,b=self.retire.get(key,(1.,9.));flag=mapping[e.driver,e.team][1];self.retire[key]=(a+flag,b+not_flag(flag))
            self.recent[e.driver]=.75*self.recent.get(e.driver,0.)+.25*float(target)
        self.last_date=race.date;self.races+=1
    def retirement_risk(self,e):
        a,b=self.retire.get(e.team,(1.,9.));return a/(a+b)

def not_flag(flag):return int(not flag)

def ranking_distribution(mean,cov,seed=42,samples=8192,temperature=.30):
    validate_simulation(seed,samples)
    if type(temperature) not in (int,float) or not np.isfinite(temperature) or temperature<=0:raise ValueError('Invalid temperature')
    mean=np.asarray(mean,float);cov=np.asarray(cov,float)
    if mean.ndim!=1:raise ValueError('Prediction mean must be one-dimensional')
    n=len(mean)
    if n<3 or cov.shape!=(n,n) or not np.all(np.isfinite(mean)) or not np.all(np.isfinite(cov)) or not np.allclose(cov,cov.T):raise ValueError('Invalid prediction covariance')
    eig,U=np.linalg.eigh(cov)
    if eig[0]<-1e-8:raise ValueError('Non-PSD forecast covariance')
    factor=U*np.sqrt(np.maximum(eig,0));rng=np.random.default_rng(seed);counts=np.zeros((n,n),dtype=np.int64)
    for start in range(0,samples,8192):
        k=min(8192,samples-start);scores=mean+rng.normal(size=(k,n))@factor.T+temperature*rng.gumbel(size=(k,n));order=np.argsort(-scores,axis=1)
        np.add.at(counts,(order.ravel(),np.tile(np.arange(n),k)),1)
    # uniform pseudocount: preserves row and column normalization, avoids zero log score
    return (counts+1/n)/(samples+1)
