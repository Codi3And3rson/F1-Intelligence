"""Dimension-general synthetic reference kernel, not a fitted F1 predictor.
No network, database, acquisition, or external agent side effects.
"""
import numpy as np
from scipy.special import logsumexp
from scipy.linalg import cho_factor,cho_solve

def global_reference(x,t,y,history,cov,forecast_x,forecast_t,weights=None,noise=1.,scales=(.01,.25,4.),noise_scales=(1.,1.75,3.),noise_prior=(.7,.2,.1)):
    """Shared known weights; conditional Gaussian global scale/ramp mixture.
    Return forecast means, latent variances, posterior weights. A reference interface,
    not an exact reproduction of the fixed 8-feature D3B model. No fitted parameters.
    """
    x=np.asarray(x,float);t=np.asarray(t,float);y=np.asarray(y,float);h=np.asarray(history,float);C=np.asarray(cov,float);F=np.asarray(forecast_x,float);ft=np.asarray(forecast_t,float); n,p=x.shape
    w=np.ones(n) if weights is None else np.asarray(weights,float)
    if t.shape!=(n,) or y.shape!=(n,) or h.shape!=(p,) or C.shape!=(p,p) or F.ndim!=2 or F.shape[1]!=p or ft.shape!=(len(F),) or w.shape!=(n,) or not all(np.isfinite(a).all() for a in (x,t,y,h,C,F,ft,w)) or np.any(w<=0) or noise<=0: raise ValueError('invalid observation or prior shapes/values')
    if not np.allclose(C,C.T):raise ValueError('covariance must be symmetric')
    if not len(scales) or any(s<=0 for s in scales) or len(noise_scales)!=len(noise_prior) or any(s<=0 for s in noise_scales) or any(s<=0 for s in noise_prior):raise ValueError('invalid scale bank')
    # PSD prior, positive noise; reject indefinite priors explicitly.
    if np.linalg.eigvalsh(C)[0]<-1e-10:raise ValueError('covariance must be positive semidefinite')
    r=y-x@h; XC=x@C; FC=F@C; baseK=XC@x.T;baseCross=FC@x.T;baseV=np.einsum('ij,ij->i',FC,F); prior=np.asarray(noise_prior)/sum(noise_prior)
    means=[];vars=[];logs=[];labels=[]
    for scale in scales:
        for ramp in (False,True):
            A=x*t[:,None] if ramp else x;G=F*ft[:,None] if ramp else F
            cross=baseCross+scale*(G@A.T);v=baseV+scale*np.sum(G*G,axis=1)
            for ns,pr in zip(noise_scales,prior):
                K=baseK+scale*A@A.T+np.diag(noise*ns**2/w);fac=cho_factor(K);alpha=cho_solve(fac,r)
                means.append(F@h+cross@alpha);vars.append(np.maximum(0,v-np.einsum('ij,ji->i',cross,cho_solve(fac,cross.T))))
                logs.append(np.log(pr)-np.log(2*len(scales))-.5*(r@alpha+2*np.log(np.diag(fac[0])).sum()+n*np.log(2*np.pi)));labels.append((scale,ramp,ns))
    probs=np.exp(logs-logsumexp(logs));means=np.array(means);vars=np.array(vars);mean=probs@means;variance=probs@(vars+(means-mean)**2)
    return {'mean':mean,'latent_variance':variance,'hypothesis_probability':probs,'hypotheses':labels}

def attribution_status(*,structurally_identifiable,independent_evidence,validated_for_regime):
    """Fail closed; no automated causal certification. Caller must establish flags."""
    if not structurally_identifiable:return 'UNIDENTIFIABLE'
    if not independent_evidence:return 'INSUFFICIENT_INDEPENDENT_EVIDENCE'
    if not validated_for_regime:return 'UNVALIDATED_REGIME'
    return 'ELIGIBLE_FOR_ATTRIBUTION_REVIEW'
