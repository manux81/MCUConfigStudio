"""Integer-mode clock planner. RM rev 11 figs 59–60, 68–69, table 121, eq 5.
Frequency estimates, not electrical validation or an initialization sequence."""
SYSTEM=[('CORE_CLK','core_div',8),('AIPS_PLAT_CLK','platform_div',8),('AIPS_SLOW_CLK','slow_div',16),('HSE_CLK','hse_div',8),('DCM_CLK','dcm_div',8),('LBIST_CLK','lbist_div',8),('QSPI_MEM_CLK','qspi_mem_div',8)]
BASE=['FIRC_CLK','FXOSC_CLK']; TIMER=BASE+['AIPS_PLAT_CLK']; CAN=TIMER

def muxes(device):
    big=device=='S32K358'; can_sources=CAN+(['CORE_CLK'] if big else []); eth='GMAC' if big else 'EMAC'
    rx=eth+'_EXT_RX';tx=eth+'_EXT_TX'; ethsrc=BASE[:1]+[rx,tx]+(['PLL_PHI0_CLK','PLL_AUX_PHI0_CLK'] if big else [])
    run=['FIRC_CLK','SIRC_CLK','FXOSC_CLK','SXOSC_CLK','PLL_PHI0_CLK','PLL_PHI1_CLK','CORE_CLK','HSE_CLK','AIPS_PLAT_CLK','AIPS_SLOW_CLK',rx,tx]+(['PLL_AUX_PHI0_CLK','PLL_AUX_PHI1_CLK','PLL_AUX_PHI2_CLK'] if big else [])
    rows=[(1,'STM0_CLK',TIMER,2),(2,'STM1_CLK',TIMER,2),(3,'FLEXCAN0_2_PE_CLK',can_sources,4),(4,'FLEXCAN3_7_PE_CLK' if big else 'FLEXCAN3_5_PE_CLK',can_sources,4),(5,'CLKOUT_STANDBY',['FIRC_CLK','SIRC_CLK','FXOSC_CLK','SXOSC_CLK','AIPS_SLOW_CLK'],8),(6,'CLKOUT_RUN',run,64),(7,eth+'_CLK_RX',ethsrc,64),(8,eth+'_CLK_TX',ethsrc if big else ['FIRC_CLK',tx],64),(9,eth+'_CLK_TS',BASE+['PLL_PHI0_CLK',rx,tx]+(['PLL_AUX_PHI0_CLK'] if big else []),64),(10,'QSPI_SFCK',BASE+['PLL_PHI1_CLK'],8),(11,'TRACE_CLK',BASE+['PLL_PHI0_CLK','PLL_PHI1_CLK'],8)]
    if big:rows.extend([(13,'STM2_CLK',TIMER,2),(14,'uSDHC_PER_CLK',BASE+['PLL_PHI1_CLK','PLL_AUX_PHI2_CLK'],2)])
    return rows
DEFAULT={'source':'FIRC','fxosc':16.0,'firc':48.0,'pll_mult':30,'pll_pre':1,'pll_post':3,'pll_odiv':1,'pll_phi1_div':6,'core_div':1,'platform_div':2,'slow_div':4,'hse_div':2,'dcm_div':2,'lbist_div':2,'qspi_mem_div':2,'aux_mult':40,'aux_pre':1,'aux_odiv':1,'aux_phi0':4,'aux_phi1':8,'aux_phi2':8,'eth_rx':25.0,'eth_tx':25.0,'rtc_src':'SIRC_CLK','rtc_div':'1'}
for i in range(1,15):DEFAULT.update({f'mux{i}_src':'FIRC_CLK',f'mux{i}_div':1})

def evaluate(c,device='S32K344'):
    c=DEFAULT|c; r={'FIRC_CLK':c['firc'],'FXOSC_CLK':c['fxosc'],'SIRC_CLK':.032,'SXOSC_CLK':.032768}
    r['VCO_CLK']=c['fxosc']*c['pll_mult']/c['pll_pre'];r['PLLODIV2_CLK']=r['VCO_CLK']/c['pll_odiv'];r['PLL_PHI0_CLK']=r['PLLODIV2_CLK']/c['pll_post'];r['PLL_PHI1_CLK']=r['PLLODIV2_CLK']/c['pll_phi1_div'];r['PLL (ideal)']=r['PLL_PHI0_CLK']
    if device=='S32K358':
        r['AUX_VCO_CLK']=c['fxosc']*c['aux_mult']/c['aux_pre'];r['AUX_ODIV2_CLK']=r['AUX_VCO_CLK']/c['aux_odiv']
        for n in range(3):r[f'PLL_AUX_PHI{n}_CLK']=r['AUX_ODIV2_CLK']/c[f'aux_phi{n}']
    sys=r['PLL_PHI0_CLK'] if c['source']=='PLL' else r['FIRC_CLK'];r['SYSTEM_MUX']=sys
    for name,key,_ in SYSTEM:r[name]=sys/c[key]
    eth='GMAC' if device=='S32K358' else 'EMAC';r[eth+'_EXT_RX']=c['eth_rx'];r[eth+'_EXT_TX']=c['eth_tx']
    for i,out,sources,maxdiv in muxes(device):
        src=c[f'mux{i}_src'];r[out]=r[src]/c[f'mux{i}_div'] if src in sources else 0
    # S32K3XXRM Rev. 11, figure 84 (p.948): LPSPI0 uses AIPS_PLAT;
    # LPSPI1..5 use AIPS_SLOW on both supported devices.
    for i in range(6):r[f'LPSPI{i}_CLK']=r['AIPS_PLAT_CLK' if i==0 else 'AIPS_SLOW_CLK']
    r['RTC_CLK']=r[c['rtc_src']];r['RTC_COUNTER_CLK']=r['RTC_CLK']/int(c['rtc_div'])
    for i in range(8 if device=='S32K358' else 6):r[f'FLEXCAN{i}_PE_CLK']=r['FLEXCAN0_2_PE_CLK' if i<3 else 'FLEXCAN3_7_PE_CLK' if device=='S32K358' else 'FLEXCAN3_5_PE_CLK']
    return r

def warnings(c,device):
    c=DEFAULT|c;w=[]
    if not 8<=c['fxosc']<=40:w.append('FXOSC outside 8–40 MHz')
    for name,key,maximum in SYSTEM:
        if not 1<=c[key]<=maximum:w.append(f'{name}: divider outside 1–{maximum}')
    for i,out,sources,maxdiv in muxes(device):
        if c[f'mux{i}_src'] not in sources or not 1<=c[f'mux{i}_div']<=maxdiv:w.append(f'MUX {i}: invalid selection/divider')
    if c['pll_pre'] not in range(1,8) or c['pll_odiv'] not in range(1,64) or not 1<=c['pll_post']<=16 or not 1<=c['pll_phi1_div']<=16:w.append('PLL divider out of range')
    if all(isinstance(c[k],(int,float)) and c[k]>0 for k in ('pll_pre','pll_odiv','pll_post','pll_phi1_div','core_div')):
        if evaluate(c,device)['CORE_CLK']>160 and device=='S32K344':w.append('CORE_CLK above 160 MHz (S32K344)')
    if c['rtc_src'] not in ['SIRC_CLK','SXOSC_CLK','FIRC_CLK','FXOSC_CLK'] or str(c['rtc_div']) not in ['1','32','512','16384']:w.append('Invalid RTC source or divider')
    try:w.extend(pll_warnings(c,device)+limit_warnings(c,device))
    except (TypeError,ValueError,ZeroDivisionError,KeyError):pass
    return w

# ---------------------------------------------------------------------------
# PLL and domain limits.
#
# PLL limits: S32K3xx data sheet, table "PLL" (section 11.3): PLL input after
# the reference divider 8-40 MHz, VCO 640-1280 MHz, PLL_PHIn output 48-320 MHz.
# The VCO model matches the NXP RTD wizard data (Clock_Ip_Cfg.c for S32K344:
# FXOSC 16 MHz, RDIV 2, MFI 120 -> 960 MHz; PLL_POSTDIV 2; PHI0/PHI1 /3).
#
# Domain limits for S32K344 are the NXP wizard's 160 MHz configuration
# (CORE 1:1, AIPS_PLAT /2, AIPS_SLOW /4, HSE /2, DCM /4, LBIST /4).  For S32K358
# only the 240 MHz core limit (data sheet) is checked; other domain limits are
# not asserted without a verified source.
PLL_IN=(8.0,40.0);PLL_VCO=(640.0,1280.0);PLL_PHI=(48.0,320.0)
LIMITS={'S32K344':{'CORE_CLK':160,'AIPS_PLAT_CLK':80,'AIPS_SLOW_CLK':40,'HSE_CLK':80,'DCM_CLK':40,'LBIST_CLK':40,'QSPI_MEM_CLK':160},
        'S32K358':{'CORE_CLK':240}}
PLL_OUTPUTS=('PLL_PHI0_CLK','PLL_PHI1_CLK')

def uses(c,clock,device='S32K344'):
    """True when the selected tree consumes ``clock`` (system mux or a peripheral mux)."""
    c=DEFAULT|c
    if clock=='PLL_PHI0_CLK' and c['source']=='PLL':return True
    if clock=='FXOSC_CLK' and (uses(c,'PLL_PHI0_CLK',device) or uses(c,'PLL_PHI1_CLK',device) or c['rtc_src']=='FXOSC_CLK'):return True
    if clock=='SXOSC_CLK' and c['rtc_src']=='SXOSC_CLK':return True
    return any(c[f'mux{i}_src']==clock for i,_,sources,_ in muxes(device) if clock in sources)

def uses_pll(c,device='S32K344'):return any(uses(c,name,device) for name in PLL_OUTPUTS)

def pll_warnings(c,device='S32K344'):
    """Electrical PLL range checks; only applied when the PLL feeds a used clock."""
    c=DEFAULT|c
    if not uses_pll(c,device):return []
    w=[];r=evaluate(c,device);fin=c['fxosc']/c['pll_pre']
    if not PLL_IN[0]<=fin<=PLL_IN[1]:w.append(f'PLL input {fin:g} MHz outside {PLL_IN[0]:g}–{PLL_IN[1]:g} MHz (FXOSC/RDIV)')
    if c['pll_mult']!=int(c['pll_mult']):w.append('PLL MFI must be an integer in integer mode')
    if not PLL_VCO[0]<=r['VCO_CLK']<=PLL_VCO[1]:w.append(f"PLL VCO {r['VCO_CLK']:g} MHz outside {PLL_VCO[0]:g}–{PLL_VCO[1]:g} MHz")
    for name in PLL_OUTPUTS:
        if uses(c,name,device) and not PLL_PHI[0]<=r[name]<=PLL_PHI[1]:w.append(f'{name} {r[name]:g} MHz outside {PLL_PHI[0]:g}–{PLL_PHI[1]:g} MHz')
    return w

def limit_warnings(c,device='S32K344'):
    r=evaluate(DEFAULT|c,device);w=[]
    for name,maximum in LIMITS.get(device,{}).items():
        if name=='CORE_CLK':continue  # reported by warnings() with its historic wording
        if r[name]>maximum+1e-9:w.append(f'{name} {r[name]:g} MHz above {maximum} MHz ({device})')
    if device=='S32K358' and r['CORE_CLK']>240+1e-9:w.append('CORE_CLK above 240 MHz (S32K358)')
    return w

def solve(target_core,device='S32K344',fxosc=None,base=None):
    """Automatic "resolve clock issues": PLL-based plan for a core frequency.

    Returns a new clock dict (``base`` is not modified) with integer RDIV/MFI/
    ODIV2/PHI dividers that hit ``target_core`` MHz exactly and the smallest
    system dividers that keep every checked domain within its limit.  Raises
    ValueError when no exact integer solution exists.
    """
    c=dict(DEFAULT|(base or {}))
    if fxosc is not None:c['fxosc']=float(fxosc)
    core_max=LIMITS.get(device,{}).get('CORE_CLK',160)
    if not PLL_PHI[0]<=target_core<=min(core_max,PLL_PHI[1]):raise ValueError(f'Core target must be {PLL_PHI[0]:g}–{min(core_max,PLL_PHI[1]):g} MHz on {device}')
    best=None
    for pre in range(1,8):
        fin=c['fxosc']/pre
        if not PLL_IN[0]<=fin<=PLL_IN[1]:continue
        for odiv in range(1,64):
            for post in range(1,17):
                vco=target_core*odiv*post;mult=vco/fin
                if not PLL_VCO[0]<=vco<=PLL_VCO[1] or abs(mult-round(mult))>1e-9 or not 1<=round(mult)<=255:continue
                # Prefer the NXP wizard shape: low RDIV, ODIV2=2, VCO near 960 MHz.
                score=(abs(odiv-2),abs(vco-960),pre,post)
                if best is None or score<best[0]:best=(score,pre,round(mult),odiv,post)
    if best is None:raise ValueError(f'No integer PLL solution for {target_core:g} MHz from FXOSC {c["fxosc"]:g} MHz')
    _,c['pll_pre'],c['pll_mult'],c['pll_odiv'],c['pll_post']=best
    c['source']='PLL'
    odiv2=c['fxosc']/c['pll_pre']*c['pll_mult']/c['pll_odiv']
    # PHI1 feeds QSPI/trace planning; keep it at or below the core clock.
    c['pll_phi1_div']=next(d for d in range(1,17) if PLL_PHI[0]<=odiv2/d<=target_core or d==16)
    limits=LIMITS.get(device,{})
    for name,key,maximum in SYSTEM:
        limit=limits.get(name)
        if name=='CORE_CLK':c[key]=1;continue
        if limit is None:continue
        c[key]=next((d for d in range(1,maximum+1) if target_core/d<=limit+1e-9),maximum)
    if limit_warnings(c,device) or pll_warnings(c,device):raise ValueError('; '.join(limit_warnings(c,device)+pll_warnings(c,device)))
    return c
