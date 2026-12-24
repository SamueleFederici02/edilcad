"""Casa inventata per le prove: versione corretta e versione con 11 errori noti."""
import ezdxf, json, os, sys
def casa(fn, bad):
    d=ezdxf.new(units=4,setup=True); m=d.modelspace()
    L={"A-MURO-PORT-M1":(50,250),"A-MURO-PORT-M2":(50,250),"A-MURO-TRAM-T1":(35,251),"A-ISOL-M1":(18,30),"A-LOCALI":(13,253),"A-PORTE-INT":(25,5),"A-PORTE-ING":(25,5),"A-QUOTE":(18,251)}
    for n,(w,c) in L.items(): d.layers.add(n,lineweight=18 if bad and "TRAM" in n else w,color=c)
    def r(l,x0,y0,x1,y1): m.add_lwpolyline([(x0,y0),(x1,y0),(x1,y1),(x0,y1)],close=True,dxfattribs={"layer":l})
    def H(l,x0,x1,y0,y1,ap=()):
        for a,b in ap: r(l,x0,y0,a,y1); x0=b
        r(l,x0,y0,x1,y1)
    def V(l,y0,y1,x0,x1,ap=()):
        for a,b in ap: r(l,x0,y0,x1,a); y0=b
        r(l,x0,y0,x1,y1)
    N=8880 if bad else 9000; E=60 if bad else 100
    ing=780 if bad else 900
    H("A-MURO-PORT-M1",0,12000,0,300,[(1000,3000),(4000,4000+ing),(6200,7600),(9300,10900)])
    H("A-MURO-PORT-M1",0,12000,8700,N,[(1200,3000),(5200,6000),(10000,11400)])
    V("A-MURO-PORT-M1",300,8700,0,300); V("A-MURO-PORT-M1",300,8700,11700,12000)
    H("A-ISOL-M1",0,12000,-100,0,[(1000,3000),(4000,4000+ing),(6200,7600),(9300,10900)])
    H("A-ISOL-M1",0,12000,N,N+100,[(1200,3000),(5200,6000),(10000,11400)])
    V("A-ISOL-M1",0,N,-100,0); V("A-ISOL-M1",0,N,12000,12000+E)
    dx=3700 if bad else 4300; sx=9700 if bad else 8400; pd=700 if bad else 800
    H("A-MURO-PORT-M2",300,11700,4400,4650,[(2200,3000),(4800,5250),(7300,8100)])
    m.add_line((2200,4400),(3000,4400),dxfattribs={"layer":"A-PORTE-INT"})
    m.add_line((7300,4400),(8100,4400),dxfattribs={"layer":"A-PORTE-INT"})
    m.add_line((4000,0),(4000+ing,0),dxfattribs={"layer":"A-PORTE-ING"})
    t=80 if bad else 100
    V("A-MURO-TRAM-T1",300,4400,5300,5400,[(3000,3800)]); V("A-MURO-TRAM-T1",300,4400,8400,8400+t,[(3000,3800)])
    for x in (5300,8400): m.add_line((x,3000),(x,3800),dxfattribs={"layer":"A-PORTE-INT"})
    V("A-MURO-TRAM-T1",4650,8700,dx,dx+100); V("A-MURO-TRAM-T1",4650,8700,6900,7000,[(5000,5800)])
    V("A-MURO-TRAM-T1",4650,8700,sx,sx+100,[(5000,5000+pd)])
    m.add_line((6900,5000),(6900,5800),dxfattribs={"layer":"A-PORTE-INT"}); m.add_line((sx,5000),(sx,5000+pd),dxfattribs={"layer":"A-PORTE-INT"})
    R=[("Soggiorno","soggiorno",300,300,5300,4400,2700,1.8 if bad else 3.0),("Cucina","cucina",5400,300,8400,4400,2700,2.0),("Camera 1","camera singola",8400+t,300,11700,4400,2700,2.2),
       ("Camera 2","camera doppia",300,4650,dx,8700,2700,2.5),("Bagno","bagno",dx+100,4650,6900,8700,2300 if bad else 2400,None),("Corridoio","corridoio",7000,4650,sx,8700,2400,None),("Camera 3","camera singola",sx+100,4650,11700,8700,2700,2.0)]
    for n,_,x0,y0,x1,y1,_,_ in R:
        r("A-LOCALI",x0,y0,x1,y1); m.add_text(n,height=220,dxfattribs={"layer":"A-LOCALI"}).set_placement((x0+350,y0+700))
    for a,b,txt in ((300,dx,f"{(dx-300)/1000+(.2 if bad else 0):.2f}".replace(".",",")),(dx+100,6900,"<>"),(7000,sx,"<>")):
        m.add_linear_dim(base=(a,9700),p1=(a,9200),p2=(b,9200),text=txt,dimstyle="EZDXF",override={"dimtxt":200,"dimasz":120,"dimlfac":.001,"dimdec":2,"dimexo":50,"dimexe":80,"dimscale":1},dxfattribs={"layer":"A-QUOTE"}).render()
    d.saveas(fn+".dxf")
    c=lambda n:f"Capitolato di prova, art. {n}"
    S=lambda n,mm,l,lay,a:{"nome":n,"spessore_mm":mm,"lambda":l,"layer":lay,"fonte":c(a)}
    json.dump({"intervento":"riqualificazione","zona_climatica":"E","ags_slv_g":0.06,"tolleranza_mm":2,"layer":{n:{"linea_mm":w/100} for n,(w,_) in L.items()},
     "pacchetti":[{"codice":"M1","tipo":"parete","portante":True,"blocco":"semipieni","strato_portante":"Blocco semipieno","altezza_mm":2700,"verifica_termica":True,"spessore_totale_mm":430,"fonte":c("3.1"),
       "strati":[S("Intonaco interno",15,.7,None,"3.1"),S("Blocco semipieno",300,.25 if not bad else .30,"A-MURO-PORT-M1","3.1"),S("Isolante",100,.035,"A-ISOL-M1","5.2"),S("Intonaco esterno",15,.9,None,"5.2")]},
      {"codice":"M2","tipo":"parete","portante":True,"blocco":"pieni","altezza_mm":2700,"spessore_totale_mm":250,"fonte":c("3.2"),"strati":[S("Mattone pieno",250,None,"A-MURO-PORT-M2","3.2")]},
      {"codice":"T1","tipo":"tramezzo","portante":False,"spessore_totale_mm":100,"fonte":c("4.1"),"strati":[S("Laterizio forato",100,None,"A-MURO-TRAM-T1","4.1")]}],
     "locali":{"layer":"A-LOCALI","elenco":[dict(nome=n,tipo=t_,altezza_mm=h,**({"finestra_m2":f} if f else {})) for n,t_,_,_,_,_,h,f in R]},
     "porte":{"layer_ingresso":"A-PORTE-ING","layer_interne":"A-PORTE-INT"}},open(fn+".json","w"),ensure_ascii=False,indent=1)
if __name__ == "__main__":
    d = sys.argv[1] if len(sys.argv) > 1 else "."
    casa(os.path.join(d, "casa-corretta"), False)
    casa(os.path.join(d, "casa-con-errori"), True)
