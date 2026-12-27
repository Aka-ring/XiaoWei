"""K1 registry: formula_id primary key (ARCH §6.2 frozen)."""
from __future__ import annotations
from dataclasses import dataclass

@dataclass(frozen=True)
class FormulaMeta:
    formula_id: str
    expression: str
    unit: str | None
    source: str
    applicable: str
    calibration: str  # CAL / REF / LAB
    inputs: tuple[str, ...]

REGISTRY: dict[str, FormulaMeta] = {}

def _reg(m: FormulaMeta) -> None:
    REGISTRY[m.formula_id] = m

_reg(FormulaMeta("W-SNR", "SNR=RMS(signal)/RMS(noise_pre)", "-",
    "Mendecki 2013", "all events", "CAL", ("signal.pre_noise",)))
_reg(FormulaMeta("E-M0", "M0=mu*P", "N.m",
    "Mendecki 1999", "spectral inversion", "CAL", ("catalog.potency/M0", "ctx.mu")))
_reg(FormulaMeta("E-MW", "Mw=2/3*log10(M0)-9.1 (M0 in N.m)", "-",
    "Hanks-Kanamori 1979 DOI 10.1029/JB084iB05p02348", "M0>0", "CAL", ("E-M0",)))
_reg(FormulaMeta("W-PGA", "PPV=max|v(t)|", "counts_UNCALIBRATED (NOT mm/s)",
    "Mendecki 1999", "far-field SNR>=3", "CAL", ("signal.v", "station.R", "snr")))
_reg(FormulaMeta("W-FDOM", "fE=argmax|V(f)|^2 (~f0 under w-2 model)", "Hz",
    "Mendecki 2013", "far-field SNR>=3", "CAL", ("signal.spectrum",)))
_reg(FormulaMeta("E-E", "E=Ep+Es spectral integral", "J",
    "Mendecki 1999", "3-comp broadband", "CAL", ("signal.Ep/Es", "catalog.E")))
_reg(FormulaMeta("E-P", "P potency direct, else P=M0/mu back-calc", "m3",
    "Mendecki 1999", "spectral inversion", "CAL", ("catalog.potency/M0", "ctx.mu")))
_reg(FormulaMeta("E-ME", "Me=2/3*log10(E)-2.9 (E in J)", "-",
    "Choy-Boatwright 1995 DOI 10.1029/95JB01969", "E>0 measured", "CAL", ("E-E",)))
_reg(FormulaMeta("E-DME", "dM=Me-Mw", "-",
    "Bormann-Di Giacomo 2011 DOI 10.1007/s10950-010-9219-2", "ME+MW present", "REF", ("E-ME", "E-MW")))
_reg(FormulaMeta("E-DSIG", "dsig=7/16*M0/r^3, r=0.32*vs/f0", "Pa",
    "Brune 1970 DOI 10.1029/jb075i026p04997", "hard-rock far-field, f0 in band", "REF", ("E-M0", "f0", "ctx.vs")))
_reg(FormulaMeta("E-ESEP", "Es/Ep", "-",
    "Gibowicz-Kijko 1994; Morkel 2019 DOI 10.36487/acg_rep/1952_29_morkel", "multi-station avg n>=6", "REF", ("signal.Es/Ep",)))
_reg(FormulaMeta("E-SIGA", "sigma_a=mu*E/M0", "Pa",
    "Wyss-Brune 1968 DOI 10.1029/JB073i014p04681", "E measured M0>0", "CAL", ("E-E", "E-M0", "mu")))
_reg(FormulaMeta("E-VA", "VA=M0^2/(2*mu*E)", "m3",
    "Mendecki 1999", "same as sigma_a", "CAL", ("M0", "E", "mu")))
_reg(FormulaMeta("L-STATIC", "s=sigma_static/sigma_c", "-",
    "Li 2017 DOI 10.1016/j.jrmge.2017.04.004", "in-situ stress+UCS", "CAL", ("ctx.sigma_static/sigma_c",)))
_reg(FormulaMeta("L-DYN", "e=E/VA (fallback when PPV uncalibrated)", "J/m3",
    "Li 2014 Ch.6-7", "waveform present", "CAL", ("W-PGA or E-E+E-VA",)))
_reg(FormulaMeta("L-SD", "I_sd=s*(1+e/e0)", "-",
    "Li et al 2019 energy-index combination (thresholds locally fitted)", "L-STATIC+L-DYN", "CAL", ("L-STATIC", "L-DYN", "ctx.e0")))
_reg(FormulaMeta("L-RETAIN", "lookup lab_db k/CEF/WET_P by lithology (no event-level CEF)", "对照记录",
    "Gong-Li 2018; Gong et al 2019 DOI 10.1016/j.ijrmms.2019.03.020", "lab_db present", "LAB", ("ctx.lithology", "lab_db")))
_reg(FormulaMeta("T-B", "b=log10(e)/(Mmean-Mc), sigma_b=b/sqrt(N)", "-",
    "Aki 1965; G-R 1944", "N>=50 & span>=7d & Mc stable", "CAL", ("window[M>=Mc]",)))
_reg(FormulaMeta("T-EI", "EI=E/Ebar(M), log10Ebar=c+d*log10M0 fitted per window", "-",
    "van Aswegen-Butler 1993; Mendecki 1999", ">=30 E,M0 pairs", "CAL", ("window E,M0",)))
_reg(FormulaMeta("T-BEN", "S(t)=sum sqrt(Ei) cumulative only, no tf fit", "√J",
    "Benioff cumulative", "window E, missing<=30%", "REF", ("window E",)))
_reg(FormulaMeta("T-RATE", "lam=N/dt + E_rate + density", "/day",
    "engineering general", "N>=50 & span>=7d", "CAL", ("window catalog",)))

P0_ORDER = ["W-SNR", "E-M0", "E-MW", "W-PGA", "W-FDOM", "E-P", "E-E", "E-ME", "E-DME",
            "E-SIGA", "E-VA", "E-DSIG", "E-ESEP",
            "L-STATIC", "L-DYN", "L-SD", "L-RETAIN",
            "T-B", "T-EI", "T-BEN", "T-RATE"]
