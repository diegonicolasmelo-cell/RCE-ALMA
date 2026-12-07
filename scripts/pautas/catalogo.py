"""Genera el catálogo de pautas PCIAAS v0.6 (textos + geometría) desde el PDF original."""
import pdfplumber, json, re, sys
PAGS=[5,6,8,9,10,11,12,13,14,17,18,19,20,21,22,23,25,26,27,30,34]
GRUPO={5:'PRECAUCIONES ESTÁNDAR',6:'PRECAUCIONES ESTÁNDAR',8:'PRECAUCIONES ESTÁNDAR',9:'PRECAUCIONES ESTÁNDAR',10:'PRECAUCIONES ESTÁNDAR',11:'PRECAUCIONES ESTÁNDAR',
 12:'AISLAMIENTOS',13:'AISLAMIENTOS',14:'AISLAMIENTOS',17:'CUP',18:'CUP',22:'CUP',19:'CVC',20:'CVC',21:'CVC',23:'DVE',25:'NAVM',26:'NAVM',27:'NAVM',30:'AMBIENTE',34:'AMBIENTE'}
NOTAS={21:{'titulo':'(*) Indicación médica','items':['Infusiones prolongadas de soluciones hipertónicas.','Administración drogas vaso activas.','Administración Nutrición parenteral.','Monitorización hemodinámica: Presión venosa central.','Ausencia de accesos vasculares periféricos.','Administración simultanea de medicamentos incompatibles por un catéter con lumen múltiple.','Gran cirugía que implique pérdida de fluidos y sangre en el intra operatorio.']},
22:{'titulo':'(*) Indicación médica','items':['Resolver obstrucciones bajas o anatómicas de la vía urinaria','Derivar orina en intervenciones prolongadas','Monitoreo de diuresis en pacientes con inestabilidad hemodinámica.','Pacientes sedados y/o con bloqueo neuromuscular en unidades críticas de adultos, pediátricas y neonatales.','En pacientes con úlcera por presión en región sacra, o heridas perineales que son incontinentes.','Pacientes críticos o post operados sometidos a monitoreo de presión intra abdominal.','En forma excepcional en pacientes con vejiga neurogénica (se prefiere el cateterismo intermitente)']}}
def cl(vals,tol=1.6):
    out=[]
    for v in sorted(vals):
        if out and v-out[-1][-1]<=tol: out[-1].append(v)
        else: out.append([v])
    return [sum(g)/len(g) for g in out]
def norm(s): return re.sub(r'\s+',' ',s).strip()
def texto(ws):
    ws=sorted(ws,key=lambda w:(round(w['top']/3),w['x0']))
    return norm(' '.join(w['text'] for w in ws))
def campo(lbl):
    l=lbl.lower()
    if l.startswith('iniciales antis'): return 'producto'
    if l.startswith('iniciales'): return 'supervisado'
    if l.startswith('estamento'): return 'estamento'
    if l.startswith('rut'): return 'paciente'
    if l.startswith('fecha'): return 'fecha'
    raise Exception('campo? '+lbl)
R=lambda v: round(v,2)
def pagina(pdf,n):
    p=pdf.pages[n-1]
    W=p.extract_words()
    tabs=p.find_tables()
    main=[t for t in tabs if any(w['text']=='Cumple' and t.bbox[1]<=w['top']<=t.bbox[3] for w in W)][0]
    tx0,ty0,tx1,ty1=main.bbox
    E=[e for e in p.edges if e['x0']>=tx0-2 and e['x1']<=tx1+2 and e['top']>=ty0-2 and e['bottom']<=ty1+2]
    vx=cl([e['x0'] for e in E if e['orientation']=='v'])
    inn=[w for w in W if ty0-1<=w['top']<=ty1+1 and tx0-1<=w['x0']<=tx1+1]
    ans=[w for w in inn if w['text'] in ('Si','No','N/A')]
    firstans=min(w['x0'] for w in ans)
    left=max(x for x in vx if x<firstans-1)
    mid=tx0+(left-tx0)*0.5
    hy=cl([e['top'] for e in E if e['orientation']=='h' and e['x0']<mid<e['x1']]+[ty0,ty1])
    bands=[]
    for a,b in zip(hy,hy[1:]):
        if b-a<2.5: continue
        ws=[w for w in inn if w['top']>=a-1 and w['bottom']<=b+1.5 and w['x0']<left]
        aws=sorted([w for w in inn if w['top']>=a-1 and w['bottom']<=b+1.5 and w['text'] in ('Si','No','N/A') and w['x0']>left],key=lambda w:w['x0'])
        bands.append(dict(y0=a,y1=b,t=texto(ws),ans=aws))
    # fusionar: vacía → hacia adelante; texto que empieza en minúscula → hacia atrás
    m=[]; pend=None
    for b in bands:
        if pend is not None: b=dict(b,y0=pend); pend=None
        if not b['t'] and not b['ans']: pend=b['y0']; continue
        if m and b['t'] and b['t'][0].islower() and not b['ans'] and not m[-1]['ans']:
            m[-1]=dict(m[-1],y1=b['y1'],t=m[-1]['t']+' '+b['t']); continue
        m.append(b)
    if pend is not None: m[-1]=dict(m[-1],y1=bands[-1]['y1'])
    # columnas desde la primera cabecera de respuestas
    h0=next(b for b in m if b['ans'])
    def borde(x,lado):
        c=[v for v in vx if (v<x if lado<0 else v>x)]
        return max(c) if lado<0 else min(c)
    opts=[w['text'] for w in h0['ans']]
    porObs=3 if 'N/A' in opts else 2
    cols=[]
    for i,w in enumerate(h0['ans']):
        c=(w['x0']+w['x1'])/2
        cols.append(dict(obs=i//porObs,op={'Si':'S','No':'N','N/A':'NA'}[w['text']],x0=R(borde(c,-1)),x1=R(borde(c,1))))
    nobs=len(cols)//porObs
    obsx=[(min(c['x0'] for c in cols if c['obs']==k),max(c['x1'] for c in cols if c['obs']==k)) for k in range(nobs)]
    campos=[]; reqs=[]; cumple=None; seccion=None; cabezas=[]; ti=None
    for b in m:
        if b['ans']:
            seccion=b['t']; cabezas.append(dict(t=b['t'],y0=R(b['y0']),y1=R(b['y1']))); continue
        if not cabezas:
            campos.append(dict(id=campo(b['t']),etiqueta=b['t'],y0=R(b['y0']),y1=R(b['y1']))); continue
        if b['t']=='Cumple': cumple=dict(y0=R(b['y0']),y1=R(b['y1'])); continue
        r=dict(texto=b['t'],y0=R(b['y0']),y1=R(b['y1']))
        r['seccion']=seccion
        reqs.append(r)
    # encabezado (sobre la tabla): título, objetivo, instrucción, SERVICIO/SUPERVISOR
    sobre=[w for w in W if 117<w['top']<ty0-1]
    lineas={}
    for w in sorted(sobre,key=lambda w:(w['top'],w['x0'])):
        k=next((k for k in lineas if abs(k-w['top'])<3),w['top']); lineas.setdefault(k,[]).append(w)
    L=[(k,norm(' '.join(x['text'] for x in sorted(v,key=lambda x:x['x0']))),v) for k,v in sorted(lineas.items())]
    ks=[k for k,t,v in L if 'SUPERVISOR' in t][0]
    titulo=[t for k,t,v in L if k<ks-2]
    txt=' '.join(t for k,t,v in L if k>ks+2)
    sv=[(k,v) for k,t,v in L if 'SUPERVISOR' in t][0]
    ws=sv[1]
    ky=sv[0]
    C=sorted([c for c in p.chars if abs(c['top']-ky)<4],key=lambda c:c['x0'])
    linea=''.join(c['text'] for c in C)
    def punto(pal):
        i=linea.find(pal)
        if i<0: return None
        j=linea.find('.',i+len(pal))
        return dict(x=R(C[j]['x0']),y=R(C[j]['bottom']))
    servicio=punto('UNIDAD'); supervisor=punto('SUPERVISOR')
    # tabla de resumen
    res=[t for t in tabs if t.bbox[1]>ty1-1 and any('Total' in w['text'] and t.bbox[1]<=w['top']<=t.bbox[3] for w in W)][0]
    rx0,ry0,rx1,ry1=res.bbox
    RE=[e for e in p.edges if e['x0']>=rx0-2 and e['x1']<=rx1+2 and e['top']>=ry0-2 and e['bottom']<=ry1+2]
    rv=cl([e['x0'] for e in RE if e['orientation']=='v']); rh=cl([e['top'] for e in RE if e['orientation']=='h'])
    resumen=dict(x0=R(rv[-2]),x1=R(rv[-1]),filas=[[R(a),R(b)] for a,b in zip(rh,rh[1:]) if b-a>3])
    nota=NOTAS.get(n)
    if len(cabezas)<2:
        for r in reqs: r.pop('seccion',None)
    num=re.match(r'(\d+)\.',titulo[0]).group(1)
    return dict(pagina=n,numero=int(num),grupo=GRUPO[n],titulo=titulo,instrucciones=norm(txt),
        nObs=nobs,opciones=['S','N','NA'][:porObs],columnas=cols,obsX=[[R(a),R(b)] for a,b in obsx],
        campos=campos,cabezas=cabezas,requisitos=reqs,cumple=cumple,servicio=servicio,supervisor=supervisor,resumen=resumen,
        nota=nota or None,tabla=[R(v) for v in main.bbox])
pdf=pdfplumber.open(sys.argv[1])
out=[pagina(pdf,n) for n in PAGS]
json.dump(dict(version='PCIAAS v0.6',fuente='Pautas de supervisión PCIAAS V 0.6 (Hospital San Pablo de Coquimbo), vigencia mayo 2029',ancho=612,alto=792,pautas=out),open(sys.argv[2],'w'),ensure_ascii=False,indent=1)
for x in out:
    print(x['pagina'],x['numero'],x['nObs'],''.join(x['opciones']),[c['id'] for c in x['campos']],len(x['requisitos']),'|',' '.join(x['titulo']))
    print('   ',x['instrucciones'][:200]); 
    if x['nota']: print('    NOTA:',x['nota']['titulo'])
