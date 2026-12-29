"""Build six annual review decks with native editable PPTX charts, tables and shapes."""
import argparse
from html import escape
import json
import math
from shutil import copyfile
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_TICK_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt
from lxml import etree as xml
import deck_shell
from _annual_styles import STYLES
from preview_editions import thumbnails
from _edition_timing import _timing, NS
from _transitions import sample_transition_xml

ASSET = Path(__file__).resolve().parents[1] / "assets" / "annual"
SERIF="SimSun"
SANS="Microsoft YaHei"
def emu(v):
    return round(v*6350)

def color(s):
    return RGBColor.from_string(s)

def node(name, **attrs):
    el=OxmlElement(name)
    for k,v in attrs.items():
        el.set(k,str(v))
    return el

def font(run,size,c,bold=False,face=SANS):
    run.font.size=Pt(size/2)
    run.font.name=face
    run.font.bold=bold
    run.font.color.rgb=color(c)
    r=run._r.get_or_add_rPr()
    r.set("lang","zh-CN")
    r.append(node("a:ea",typeface=face if face==SERIF else SANS))

def lines(s,n):
    """Break at clause boundaries, keeping numbers, units and punctuation attached."""
    import re
    out=[]
    for part in s.split("\n"):
        protected=set()
        for token in re.finditer(r"[+−]?\d[\d,.]*(?:%| *(?:个百分点|万元|天|月|家|年|日))?|[A-Za-z]+",part):
            protected.update(range(token.start()+1,token.end()))
        start=0
        while len(part)-start>n:
            limit=start+n
            choices=[i for i in range(start+1,limit+1) if i not in protected
                     and part[i] not in "，。、；？）！：”" and part[i-1] not in "（“"]
            if not choices:
                break
            end=max(choices,key=lambda i: i - (5 if len(part)-i<=3 else 0)
                    + (5 if part[i-1] in "，。；、" else 0))
            out.append(part[start:end].strip())
            start=end
        out.append(part[start:].strip())
    return "\n".join(out)

class Book:
    def __init__(self,k,report):
        self.k=k
        self.data=report
        (self.slug,self.name,self.paper,self.dark,self.color,self.gray,
         self.rule,self.fx,self.dur,self.gap)=STYLES[k]
        self.prs=Presentation()
        self.prs.slide_width,self.prs.slide_height=emu(1920),emu(1080)
        self.prs.core_properties.title=report["title"]
        self.prs.core_properties.author=report["dept"]
        self.slides=[]

    def start(self,i):
        self.i=i
        self.s=self.prs.slides.add_slide(self.prs.slide_layouts[6])
        self.label,self.title,self.sub=self.data["pages"][i-1]
        self.nodes=[]
        self.cues=[]
        k=self.k
        self.inverse=(k==2 and i in (1,10,14)) or (k==3 and i in (1,14)) or (k==5 and i in (1,3,10,14))
        self.bg,self.ink,self.a,self.m,self.r=self.paper,self.dark,self.color,self.gray,self.rule
        if self.inverse:
            self.bg,self.ink,self.a,self.m,self.r={
                2:("090B12","FFFFFF","9AB7FF","C1C6D8","333746"),
                3:("0C356F","FFFFFF","A7D9FF","D5E8FF","4169A0"),
                5:("063931","F7FBF6","D9BF84","C1DAD0","42695E")
            }[k]
        self.display=SERIF if k==4 else SANS
        self.num="Georgia" if k in (4,5) else "Arial"
        fill=self.s.background.fill
        fill.solid()
        fill.fore_color.rgb=color(self.bg)

    def put(self,shape,markup,beat,graphic=False):
        if beat is not None:
            self.cues.append((round(self.gap*beat),self.dur,shape.shape_id,self.fx if graphic else "fade"))
        self.nodes.append(markup)

    def text(self,x,y,w,s,size,c=None,b=False,beat=0,align="left",face=SANS,lh=1.36):
        s=str(s)
        c=c or self.ink
        height=size*lh*(1+s.count("\n"))
        shape=self.s.shapes.add_textbox(*map(emu,(x,y,w,height)))
        shape.name=s.replace("\n"," ")[:45]
        tf=shape.text_frame
        tf.auto_size=None
        tf.word_wrap=False
        tf.margin_left=tf.margin_right=tf.margin_top=tf.margin_bottom=0
        tf.vertical_anchor=MSO_ANCHOR.MIDDLE
        for idx,line in enumerate(s.split("\n")):
            p=tf.add_paragraph() if idx else tf.paragraphs[0]
            p.space_after=p.space_before=Pt(0)
            p.line_spacing=Pt(size*lh/2)
            p.alignment={"left":PP_ALIGN.LEFT,"right":PP_ALIGN.RIGHT,"center":PP_ALIGN.CENTER}[align]
            run=p.add_run()
            run.text=line
            font(run,size,c,b,face)
        html=(f'<div class="annual-copy" style="position:absolute;left:{x}px;top:{y}px;width:{w}px;'
              f'white-space:pre;color:#{c};text-align:{align};font:{700 if b else 400} {size}px/{lh} '
              f"\'{face}\',\'{SANS}\',sans-serif" + '">' + escape(s) + '</div>')
        self.put(shape,html,beat)

    def art(self,kind,x,y,w,h,c,beat=None,stroke=0,grad=None):
        # The same vectors are authored as native drawing objects and browser elements.
        if kind=="line":
            shape=self.s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,*map(emu,(x,y,x+w,y+h)))
            shape.line.color.rgb=color(c)
            shape.line.width=Pt(stroke/2)
            style=f'left:{x}px;top:{y}px;width:{math.hypot(w,h)}px;height:{stroke}px;background:#{c};transform-origin:0 0;transform:rotate({math.atan2(h,w)}rad)'
        else:
            shape=self.s.shapes.add_shape(MSO_SHAPE.OVAL if kind=="oval" else MSO_SHAPE.RECTANGLE,*map(emu,(x,y,w,h)))
            radius="50%" if kind=="oval" else "0"
            style=f'left:{x}px;top:{y}px;width:{w}px;height:{h}px;border-radius:{radius};box-sizing:border-box;'
            shape.shadow.inherit=False
            if stroke:
                shape.fill.background()
                shape.line.color.rgb=color(c)
                shape.line.width=Pt(stroke/2)
                style+=f'border:{stroke}px solid #{c}'
            else:
                shape.line.fill.background()
                if grad:
                    shape.fill.gradient()
                    shape.fill.gradient_angle=295
                    for stop,col in zip(shape.fill.gradient_stops,[c,grad]):
                        stop.color.rgb=color(col)
                    style+=f'background:linear-gradient(155deg,#{c},#{grad})'
                else:
                    shape.fill.solid()
                    shape.fill.fore_color.rgb=color(c)
                    style+=f'background:#{c}'
        self.put(shape,f'<div style="position:absolute;{style}"></div>',beat,True)
        if beat is not None and kind=="oval" and self.i in (1,10,14):
            delay,dur,ident,fx=self.cues[-1]
            effect={0:"wheel(1)",2:"circle(out)",4:"fade"}.get(self.k,fx)
            self.cues[-1]=(delay,max(640,dur),ident,effect)

    def box(self,*args,**kwargs):
        self.art("rect",*args,**kwargs)

    def motif(self):
        k=self.k
        if k==0:
            self.art("oval",1060,112,780,780,self.a,1)
            self.box(1450,112,24,780,self.bg,2)
            self.box(1060,498,780,24,self.bg,2)
            self.box(1474,522,366,370,self.ink,3)
        elif k==1:
            for j in range(7):
                self.box(1110+104*j,660-78*j,86,252+78*j,["D8E9E9","BDDADB","93C7C2","64ABA4","348883","0D6566","163752"][j],1+j*.32)
            self.box(1110,927,710,3,self.dark)
        elif k==2:
            self.art("oval",635,86,650,650,"AEC7FF",0,grad="2736AD")
            self.art("oval",663,116,594,594,"101536",.5,grad="090B12")
            self.box(570,430,780,320,self.bg)
        elif k==3:
            for j in range(12):
                self.art("line",925+58*j,845,240, -270-j*36,["255598","386BB5","5288D4","73AAE8"][j//3],1+j*.18,42)
            self.box(1050,878,770,3,"6897C7")
        elif k==4:
            self.art("oval",1250,169,355,355,"BE6946",.3)
            for j in range(23):
                self.art("line",963,654+j*11,420,-170+j*3,"898F77",1+j*.055,2)
                self.art("line",1383,484+j*14,432,101-j*3,"898F77",1+j*.055,2)
        else:
            for j in range(16):
                self.art("line",1040+j*24,858,135+j*17,-256-j*31,"D5B674" if j%4==0 else "659387",.6+j*.14,4 if j%4==0 else 2)

    def footer(self):
        k=self.k
        if k!=4: self.box(100,981,1720,2,self.r)
        self.text(100,1000,1070,self.data["org"]+"    /    "+self.data["dept"]+"     ·     "+self.data["disclaimer"],22,self.m,beat=None)
        self.text(1390,997,430,f"{self.i:02}    /    14",25,self.m,beat=None,align="right",face=self.num)

    def cover(self):
        k=self.k
        self.motif()
        self.footer()
        if k==2:
            self.text(110,233,1700,"2026",114,self.ink,True,1,"center",self.num)
            self.text(100,452,1720,self.title,124,self.ink,True,2,"center")
            self.text(100,651,1720,self.sub,56,self.a,False,3,"center")
            self.text(100,849,1720,self.data["date"],28,self.m,beat=4,align="center")
            return
        if k in (1,4,5):
            self.text(104,101,855,"经营管理    /    "+self.label,30,self.a,True,0)
            self.box(104,174,180 if k==4 else 780,3,self.a,1)
        else:
            self.text(106,86,810,self.label,33,self.ink,True,0)
        yy=[176,270,0,218,242,210][k]
        self.text(95,yy,885,"2026",[205,117,0,162,122,160][k],self.a,k not in (4,5),1,face=self.num,lh=1.1)
        yy+=[254,167,0,208,172,215][k]
        self.text(94,yy,925,self.title,[138,115,0,112,109,108][k],self.ink,k!=4,2,face=self.display)
        self.text(104,yy+[201,185,0,174,174,167][k],900,self.sub,54 if k!=4 else 48,self.m,beat=3,face=self.display)
        self.text(107,870,760,self.data["date"],29,self.m,beat=4)

    def header(self):
        self.footer()
        k=self.k
        center=k==2
        if k==0:
            self.box(99,73,26,26,self.a)
        if k==3:
            self.box(0,0,1920,13,self.a)
            self.box(101,134,12,77,self.a)
        if k==5:
            self.box(0,0,1920,111,self.dark)
        self.text(149 if k==0 else 100,49 if k==5 else 65,1720,
                  f"{self.i:02}     /     {self.label}",26,"FFFFFF" if k==5 else self.a,True,None,"center" if center else "left")
        x=137 if k==3 else 100
        size=[78,64,77,66,65,66][k]
        size=min(size,math.floor(1650/len(self.title)))
        self.text(x,120 if k!=5 else 137,1818-x,self.title,size,self.ink,k!=4,0,"center" if center else "left",self.display)
        if k in (1,4,5): self.box(100,240,1720,3 if k==1 else 1.6,self.a if k==1 else self.r,0)
        if self.i not in (5,6):
            self.text(100,259,1720,self.sub,33,self.m,beat=.5,align="center" if center else "left")
    def big(self):
        k=self.k
        value,prior,remark=self.data[f"facts{self.i}"]
        self.footer()
        center=k in (2,4)
        self.text(100,82,1720,self.label,32,self.a,True,None,"center" if center else "left")
        if k==1:
            self.box(100,165,1720,4,self.a)
            self.box(100,270,912,565,self.dark,0)
            self.text(153,362,822,value,196,"FFFFFF",True,1,face=self.num,lh=1.14)
            self.text(163,647,780,self.sub,34,"C6E3E1",beat=1)
            self.text(1104,320,715,self.title.replace("增长","增长\n"),61,self.ink,True,2)
            self.text(1104,576,720,prior,34,self.a,True,3)
            self.text(1104,655,720,lines(remark,18),31,self.m,beat=3)
        elif center:
            if k==4:
                self.art("oval",923,162,74,74,"BF6D4C",0)
                self.box(777,730,366,2,self.r)
            self.text(100,248 if k==4 else 185,1720,self.title,64 if k==4 else 75,self.ink,k==2,0,"center",self.display)
            self.text(90,336 if k==4 else 290,1740,value,221 if k==4 else 268,self.a,k==2,1,"center",self.num,1.16)
            self.text(100,637,1720,self.sub,36,self.ink,beat=1,align="center")
            self.text(100,777,1720,prior+"。"+remark,32,self.m,beat=2,align="center")
        elif k==3:
            self.text(100,178,1720,self.title,76,self.ink,True,0)
            self.box(100,365,1720,345,self.a,1,grad="103970")
            self.text(166,416,869,value,170,"FFFFFF",True,1,face=self.num)
            self.text(1050,448,695,self.sub,42,"FFFFFF",True,1)
            self.text(1050,556,695,prior,34,"E6F3FF",beat=2)
            self.text(100,801,1720,remark,46,self.dark,True,3)
        else:
            self.text(100,170,1720,self.title,76,self.ink,True,0)
            self.text(79,323,1350,value,262,self.a,k==0,1,face=self.num,lh=1.22)
            self.text(106,674,1120,self.sub,36,self.ink,beat=1)
            self.box(100,795,1720,3,self.r)
            self.text(100,849,680,prior,34,self.m,beat=2)
            self.text(750,849,1070,remark,34,self.ink,True,2,"right")
            for j in range(4):
                height=self.data["quarters"][2][j]/10
                self.box(1330+j*123,682-height,88,height,self.a if j==3 else self.r,1+j*.42)
                self.text(1328+j*123,700,92,f"Q{j+1}",24,self.m,beat=1+j*.42,align="center",face=self.num)

    def list_page(self):
        k=self.k
        items=self.data[{2:"agenda",7:"project",9:"risks"}[self.i]]
        agenda=self.i==2
        n=len(items)
        if k==0:
            for j,(title,val,body) in enumerate(items):
                y=372+j*(135 if agenda else 190)
                self.box(100,y,1720,3,self.ink)
                self.text(100,y+27,170,f"{j+1:02}",64,self.a,True,j+1,face=self.num)
                self.text(284,y+32,410,title,44,self.ink,True,j+1)
                self.text(707,y+37,640 if agenda else 490,val,34,self.a,True,j+1)
                self.text(1214,y+35,606,body if agenda else lines(body,19),29,self.m,beat=j+1,align="right" if agenda else "left")
        elif k==1:
            for j,(title,val,body) in enumerate(items):
                y=364+j*(142 if agenda else 191)
                height=115 if agenda else 162
                self.box(100,y,442,height,self.dark if not j else "E4EFF2",j+1)
                self.text(132,y+height/2-24,389,f"{j+1:02}    "+title,35,"FFFFFF" if not j else self.ink,True,j+1)
                self.text(609,y+height/2-27,650,val,37,self.a,True,j+1)
                self.text(1475 if agenda else 1110,y+height/2-(20 if agenda else 42),340 if agenda else 707,body if agenda else lines(body,22),30,self.ink,beat=j+1,align="right" if agenda else "left")
                self.box(578,y+height,1242,2,self.r)
        elif k==2:
            step=1750/n
            for j,(title,val,body) in enumerate(items):
                x=85+step*j
                if j: self.box(x,433,2,393,self.r)
                self.text(x+22,425,step-44,title,34,self.m,True,j+1,"center")
                self.text(x+15,531,step-30,val,37 if agenda else 43,self.a,True,j+1,"center")
                self.text(x+33,723 if agenda else 678,step-66,body if agenda else lines(body,16),29,self.ink,beat=j+1,align="center",lh=1.55)
        elif k==3:
            for j,(title,val,body) in enumerate(items):
                h=133 if agenda else 182
                y=378+h*j
                self.box(100,y,1720,h-13,"E6EEF9" if j%2==0 else "FFFFFF",j+1)
                self.box(100,y,110,h-13,self.a,j+1)
                mid=y+(h-13)/2
                self.text(100,mid-29,110,f"{j+1:02}",42,"FFFFFF",True,j+1,"center",self.num)
                self.text(264,mid-27,350,title,38,self.ink,True,j+1)
                self.text(674,mid-24,610,val,34,self.a,True,j+1)
                self.text(1110,mid-(19 if agenda else 39),647,body if agenda else lines(body,21),29,self.m,beat=j+1,align="right" if agenda else "left")
        elif k==4:
            for j,(title,val,body) in enumerate(items):
                x=130+(j%2)*878 if agenda else 111+j*584
                y=377+(j//2)*274 if agenda else 421
                width=778 if agenda else 511
                self.art("oval",x,y+11,18,18,self.a,j+1)
                self.text(x+44,y,width-45,f"{j+1:02}     "+title,32,self.m,beat=j+1)
                self.box(x,y+74,width,2,self.r)
                self.text(x,y+102,width,val,41 if agenda else 39,self.ink,False,j+1,face=SERIF)
                self.text(x,y+(183 if agenda else 236),width,body if agenda else lines(body,16),29,self.m,beat=j+1,lh=1.65)
        else:
            for j,(title,val,body) in enumerate(items):
                step=1740/n
                x=102+step*j
                y=382+(0 if agenda else (2-j)*57)
                self.box(x,y,step-32,919-y,self.dark if j==0 else "E0EAE3",j+1)
                self.text(x+33,y+36,step-76,f"{j+1:02}",61,"E2CB92" if j==0 else self.a,beat=j+1,face=self.num)
                self.text(x+33,y+153,step-76,title,34,"FFFFFF" if j==0 else self.dark,True,j+1)
                self.text(x+33,y+223,step-68,val,32 if agenda else 33,"E2CB92" if j==0 else self.a,True,j+1)
                self.text(x+33,807 if agenda else y+302,step-76,body if agenda else lines(body,17),26,"F3FBF8" if j==0 else self.m,beat=j+1,lh=1.4)

    def stores(self):
        k=self.k
        items=self.data["delay"]
        reverse=k in (1,4)
        center=k==2
        x=1078 if reverse else 101
        width=731
        if k in (3,5):
            self.box(x,374,width,522,self.dark,.5)
        if center:
            self.text(102,338,1716,"12 / 15",110,self.a,True,1,"center",self.num)
        else:
            self.text(x+15,390,701,"12 / 15",119,"FFFFFF" if k in (3,5) else self.a,True,1,"center",self.num)
        for j in range(15):
            xx=261+j*95 if center else x+71+(j%5)*126
            yy=526 if center else 588+(j//5)*91
            col=("C9E8FF" if k==3 else "DEC17F" if k==5 else self.a)
            self.art("oval" if k in (2,4,1) else "rect",xx,yy,64 if center else 86,64,col,
                     1.2+j*.09,4 if j>=12 else 0)
        for j,(topic,number,body) in enumerate(items):
            xx=107+j*577 if center else (102 if reverse else 903)
            yy=680 if center else 378+j*188
            w=538 if center else 895
            self.box(xx,yy,w,2,self.r)
            self.text(xx,yy+24,w,topic,36,self.ink,True,j+2,"center" if center else "left",self.display)
            self.text(xx,yy+24,w,number,34,self.a,True,j+2,"right")
            self.text(xx,yy+95,w,lines(body,18 if center else 30),28,self.m,beat=j+2,align="center" if center else "left")

    def project(self):
        """Read the lead time first, then follow the three interventions."""
        k = self.k
        vertical = k in (1, 3, 4)
        right = k == 4
        x = 1155 if right else 100
        if vertical:
            if k != 4:
                self.box(x,368,668,538,self.dark,.5)
            else:
                self.art("oval",x+88,388,493,493,"E9DDC9",.5)
            fg = self.a if right else "FFFFFF"
            self.text(x,448,668,"5 → 3",123,fg,True,1,"center",self.num)
            self.text(x,676,668,"补货周期缩短 40%",37,fg,False,1,"center",self.display)
            xx = 100 if right else 872
            for j,(name,when,detail) in enumerate(self.data["project"]):
                top = 369 + 192*j
                self.box(xx,top,940,2,self.r)
                self.text(xx,top+18,520,name,42,self.ink,True,j+2,face=self.display)
                self.text(xx+548,top+22,392,when,34,self.a,True,j+2,"right")
                self.text(xx,top+94,945,lines(detail,31),29,self.m,beat=j+2)
            return
        for row,(days,cap) in enumerate(((5,"调整前"),(3,"试点后"))):
            y = 374+row*88
            self.text(100,y,200,cap,33,self.ink,True,row+1)
            for j in range(days):
                self.box(313+j*236,y,222,52,self.r if not row else self.a,row+1)
            self.text(323+days*236,y-1,164,f"{days} 天",33,self.ink,True,row+1)
        self.text(1225,453,580,"补货周期缩短 40%",40,self.a,True,2,"right")
        for j,(name,when,detail) in enumerate(self.data["project"]):
            xx=104+j*584
            self.box(xx,629,532,4,self.a,j+2)
            self.text(xx,671,530,name,42,self.ink,True,j+2)
            self.text(xx,681,530,when,29,self.a,True,j+2,"right")
            self.text(xx,773,530,lines(detail,17),29,self.m,beat=j+2,lh=1.52)

    def target(self):
        self.footer()
        value,prior,remark=self.data["facts10"]
        k=self.k
        self.text(100,70,1720,"2027    /    年度目标",31,self.a,True,None,"center" if k==2 else "left")
        if k==2:
            # A quiet pause before the operating plan.
            for j in range(4):
                r=358+j*39
                self.art("oval",960-r,523-r,2*r,2*r,["283451","202C47","19233C","151D2E"][j],.15*j,3)
            self.text(100,249,1720,self.title,53,self.ink,True,1,"center")
            self.text(100,347,1720,value,218,self.a,True,1,"center",self.num)
            self.text(100,642,1720,self.sub,31,self.ink,beat=1,align="center")
            self.text(100,800,1720,prior+"。"+remark,30,self.m,beat=2,align="center")
            return
        if k==4:
            self.art("oval",1292,180,369,369,"C66B4D",1)
            for j in range(20):
                self.art("line",1090,600+j*14,717,-160+j*4,"929479",1+j*.06,2)
        elif k==0:
            self.box(1240,194,572,580,self.a,.5)
            self.art("oval",1320,274,412,412,self.bg,1)
            self.text(1315,415,422,"+12%",88,self.a,True,1,"center",self.num)
        elif k==3:
            self.box(1227,192,586,568,self.dark,.5,grad=self.a)
            self.text(1227,347,586,"+12%",123,"FFFFFF",True,1,"center",self.num)
            self.text(1227,562,586,"营收增长目标",35,"FFFFFF",beat=1,align="center")
        else:
            # Directly labelled comparison with a common zero.
            for j,(year,amt) in enumerate((("2026 预计",sum(self.data["quarters"][2])),("2027 目标",int(value.replace(",",""))))):
                xx=1150+j*343
                height=amt/30
                self.box(xx,748-height,294,height,self.r if not j else self.a,j+1)
                self.text(xx,655,294,f"{amt:,}",45,("FFFFFF" if k==5 else self.ink) if j==0 else self.bg,True,j+1,"center",self.num)
                self.text(xx,772,294,year,29,self.m,beat=j+1,align="center")
        self.text(98,209,984,self.title,57,self.ink,k!=4,0,face=self.display)
        self.text(87,327,1026,value,196,self.a,k not in (4,5),1,face=self.num,lh=1.15)
        self.text(106,594,956,self.sub,36,self.ink,beat=1)
        self.box(103,718,889,2,self.r)
        self.text(105,765,980,prior,36,self.ink,True,2)
        self.text(105,852,980,remark,33,self.m,beat=2)

    def growth(self):
        """A floating column chart backed by a native workbook, plus three actions."""
        actions=self.data["actions"]
        amounts=self.data["increments"]
        values=amounts+[sum(amounts)]
        labels=[a[0] for a in actions]+["合计"]
        offsets=[0,amounts[0],sum(amounts[:2]),0]
        k=self.k
        mirror=k in (0,4)
        wide=k==2
        x=970 if mirror else 100
        y=382 if wide else 435
        w=1720 if wide else 850
        h=285 if wide else 455
        first=["D94336","298779","316ACC","286AC1","A56341","17826B"][k]
        colors=[first,first,first,self.dark]
        data=CategoryChartData()
        data.categories=labels
        data.add_series("累计起点",offsets)
        data.add_series("增量（万元）",values,"#,##0")
        sh=self.s.shapes.add_chart(XL_CHART_TYPE.COLUMN_STACKED,emu(x),emu(y),emu(w),emu(h),data)
        sh.name="2027 年分渠道营收增量（万元）"
        ch=sh.chart
        ch.has_title=ch.has_legend=False
        ch.plots[0].overlap=100
        ch.plots[0].gap_width=60
        ch.font.name=SANS
        ch.font.size=Pt(13)
        ch.font.color.rgb=color(self.ink)
        ch.value_axis.minimum_scale=0
        ch.value_axis.maximum_scale=sum(amounts)*1.21
        ch.value_axis.major_unit=500
        ch.value_axis.visible=False
        ch.value_axis.has_major_gridlines=False
        ch.category_axis.tick_label_position=XL_TICK_LABEL_POSITION.LOW
        ch.category_axis.format.line.color.rgb=color(self.r)
        ch.series[0].format.fill.background()
        ch.series[0].format.line.fill.background()
        sr=ch.series[1]
        sr.format.line.fill.background()
        for point,c in zip(sr.points,colors):
            point.format.fill.solid()
            point.format.fill.fore_color.rgb=color(c)
        sr.has_data_labels=True
        dl=sr.data_labels
        dl.show_value=True
        dl.position=XL_LABEL_POSITION.CENTER
        dl.font.name="Arial"
        dl.font.size=Pt(11 if wide else 13)
        dl.font.bold=True
        dl.font.color.rgb=color("FFFFFF")
        base=h-52
        unit=(base-33)/sum(amounts)
        step=w/4
        code=[f'<path d="M0 {base} H{w}" stroke="#{self.r}" stroke-width="2"/>']
        for j,(v,baseval,c) in enumerate(zip(values,offsets,colors)):
            mid=step*(j+.5)
            yy=base-(baseval+v)*unit
            code.append(f'<rect x="{mid-step*.305}" y="{yy}" width="{step*.61}" height="{v*unit}" fill="#{c}"/>')
            code.append(f'<text x="{mid}" y="{yy+v*unit/2+8}" fill="#FFFFFF" font-size="{21 if wide else 25}" font-weight="700">{v:,}</text>')
            code.append(f'<text x="{mid}" y="{base+41}" fill="#{self.ink}">{labels[j]}</text>')
        self.text(x,y-62,w,sh.name,27,self.m,True,.7,"center" if wide else "left")
        self.put(sh,f'<svg style="position:absolute;left:{x}px;top:{y}px" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-labelledby="add-t add-d" text-anchor="middle" font-size="26"><title id="add-t">{sh.name}</title><desc id="add-d">三个渠道的增量依次累加，末柱为总计。</desc>'+"".join(code)+'</svg>',1,True)
        for j,(channel,amount,desc) in enumerate(actions):
            xx=(100 if mirror else 1020) if not wide else 100+j*588
            top=373+j*187 if not wide else 714
            width=785 if not wide else 544
            self.box(xx,top,width,2,self.r)
            self.text(xx,top+22,width,channel,36,self.ink,True,j+1,face=self.display)
            self.text(xx,top+20,width,amount,38,self.a,True,j+1,"right")
            self.text(xx,top+87,width,lines(desc,26 if not wide else 18),29,self.m,beat=j+1)

    def table(self):
        key={4:"metrics",12:"roadmap",13:"budget"}[self.i]
        rows=self.data[key]
        k=self.k
        x=156 if k in (2,4) else 100
        width=1920-2*x
        cols={"metrics":[.31,.19,.21,.29],"roadmap":[.225,.155,.155,.155,.155,.155],"budget":[.245,.19,.20,.365]}[key]
        if self.i==12:
            # Emphasize the four checkpoints without adding a second legend.
            self.box(x,345,width,3,self.r)
            self.box(x+width*.38,345,width*.155,5,self.a,1)
        if self.i==13:
            # Reserve a decision rail for the first payment, apart from the annual total.
            x=100 if k not in (0,4) else 600
            width=1220
            xx=1400 if x==100 else 100
            if k in (1,3,5):
                self.box(xx,377,420,530,self.dark,.7)
            total,paid=(float(v.split()[0].replace(",","")) for v in rows[-1][1:3])
            hero="FFFFFF" if k in (1,3,5) else self.a
            self.text(xx,460,420,"首期拨付占比",32,hero,True,1,"center",self.display)
            self.text(xx,551,420,f"{paid/total:.0%}",115,hero,True,1,"center",self.num)
            self.text(xx,758,420,f"余款 {total-paid:g} 万元",32,hero,beat=2,align="center")
        y=377
        rh=106
        table=self.s.shapes.add_table(len(rows),len(cols),emu(x),emu(y),emu(width),emu(rh*len(rows)))
        table.name=self.label
        tab=table.table
        tab.first_row=tab.banded_rows=False
        for j,sz in enumerate(cols):
            tab.columns[j].width=emu(width*sz)
        code=[]
        for i,row in enumerate(rows):
            xx=x
            for j,val in enumerate(row):
                cw=cols[j]*width
                cell=tab.cell(i,j)
                center=j!=0
                header=i==0
                bar=i>0 and j>=2 and key=="roadmap" and bool(val)
                bg=self.bg
                if k in (1,3,5): bg=self.dark if header else ("FFFFFF" if i%2 else self.r)
                if bar: bg=self.a
                if header and k==0: bg=self.dark
                fg="FFFFFF" if (header and k in (0,1,3,5)) or bar else (self.a if header or j==2 else self.ink)
                if i==4 and key=="metrics":
                    bg="F9E9DF"
                    if j==3: fg="A13522"
                if i==4 and key=="budget":
                    fg,bold=self.ink,True
                bold=header or j==0 or bar or (j==2 and key!="roadmap")
                size=(26 if header else 28) if key=="budget" else (29 if header else 32)
                cell.fill.solid()
                cell.fill.fore_color.rgb=color(bg)
                cell.margin_left=cell.margin_right=emu(23)
                cell.margin_top=cell.margin_bottom=0
                cell.vertical_anchor=MSO_ANCHOR.MIDDLE
                p=cell.text_frame.paragraphs[0]
                p.alignment=PP_ALIGN.CENTER if center else PP_ALIGN.LEFT
                p.space_before=p.space_after=Pt(0)
                r=p.add_run()
                r.text=val
                font(r,size,fg,bold,self.display if k==4 else SANS)
                pr=cell._tc.get_or_add_tcPr()
                for tag in ("lnL","lnR","lnT","lnB"):
                    edge=node("a:"+tag,w=emu(2))
                    if tag=="lnB" or (key=="roadmap" and tag=="lnR"):
                        fill=node("a:solidFill")
                        fill.append(node("a:srgbClr",val=self.r if k in (0,2,4) else self.bg))
                        edge.append(fill)
                    else: edge.append(node("a:noFill"))
                    pr.insert(0,edge)
                code.append(f'<div style="position:absolute;box-sizing:border-box;left:{xx}px;top:{y+i*rh}px;width:{cw}px;height:{rh}px;line-height:{rh}px;padding:0 23px;font-size:{size}px;color:#{fg};background:#{bg};font-weight:{700 if bold else 400};border-bottom:2px solid #{self.r if k in (0,2,4) else self.bg};text-align:{"center" if center else "left"};white-space:nowrap">{escape(val)}</div>')
                xx+=cw
        self.put(table,'<div style="position:absolute;inset:0">'+"".join(code)+'</div>',1)
    def chart(self):
        k=self.k
        categories,prior,now=self.data["quarters" if self.i==5 else "channels"]
        value,desc,detail=self.data[f"facts{self.i}"]
        x=[770,103,110,100,775,100][k]
        w=[1050,1080,1700,1105,1000,1060][k]
        y,h=(552,330) if k==2 else (405,477)
        xnote=110 if x>500 else 1268
        if k==2:
            self.text(100,245,1720,value+"   /   "+desc,42,self.a,True,1,"center")
            self.text(100,330,1720,detail,31,self.m,beat=1,align="center")
        else:
            if k in (3,5):
                self.box(1236,329,584,560,"E4EDFA" if k==3 else self.dark,.5)
            self.text(xnote,417,538,value,111,"E0C084" if k==5 else self.a,k!=4,1,face=self.num)
            self.text(xnote,602,538,desc,32,"FFFFFF" if k==5 else self.ink,True,1)
            self.text(xnote,711,525,lines(detail,16),29,"CEE1D8" if k==5 else self.m,beat=2,lh=1.5)
        self.text(x, y-84,w-450,self.sub,30,self.ink,True,.5)
        faint=["92979B","91ADBF","A6AFCC","89A9CD","B3A993","83AA9E"][k]
        for j,(label,c) in enumerate([("2025 年",faint),("2026 年",self.a)]):
            self.box(x+w-372+196*j,y-68,22,22,c,.5)
            self.text(x+w-338+196*j,y-79,145,label,27,self.m,beat=.5)
        change=[b-a for a,b in zip(prior,now)]
        unit=w/len(change)
        for j,delta in enumerate(change):
            self.text(x+j*unit,911,unit,f"同比 {delta:+,} 万元",24,self.a,True,2,"center")
        line=self.i==5 and k in (1,2,4,5)
        data=CategoryChartData()
        data.categories=categories
        for name,values in (("2025 年",prior),("2026 年",now)):
            data.add_series(name,values,"#,##0")
        typ=XL_CHART_TYPE.LINE_MARKERS if line else XL_CHART_TYPE.COLUMN_CLUSTERED
        sh=self.s.shapes.add_chart(typ,emu(x),emu(y),emu(w),emu(h),data)
        sh.name=self.sub
        chart=sh.chart
        chart.has_legend=False
        chart.has_title=False
        chart.font.name=SANS
        chart.font.size=Pt(13)
        chart.font.color.rgb=color(self.m)
        axis=chart.value_axis
        high=4200 if self.i==5 else 7800
        low=1900 if line else 0
        axis.major_unit=500 if line else 1000 if self.i==5 else 2000
        axis.maximum_scale=high
        axis.minimum_scale=low
        axis.has_major_gridlines=False
        axis.visible=False
        chart.category_axis.tick_labels.font.size=Pt(14)
        chart.category_axis.tick_labels.font.color.rgb=color(self.m)
        chart.category_axis.format.line.color.rgb=color(self.r)
        chart.category_axis.tick_label_position=XL_TICK_LABEL_POSITION.LOW
        code=[]
        n=len(categories)
        step=(w-40)/n
        base=h-62
        for j,(series,values,c) in enumerate(zip(chart.series,(prior,now),(faint,self.a))):
            series.format.fill.solid()
            series.format.fill.fore_color.rgb=color(c)
            if line:
                series.smooth=False
                series.format.line.color.rgb=color(c)
                series.format.line.width=Pt(2.5)
                series.marker.size=8
                series.marker.format.fill.solid()
                series.marker.format.fill.fore_color.rgb=color(c)
                series.marker.format.line.color.rgb=color(c)
            else: series.format.line.fill.background()
            series.has_data_labels=True
            dl=series.data_labels
            dl.show_value=True
            dl.position=(XL_LABEL_POSITION.ABOVE if j else XL_LABEL_POSITION.BELOW) if line else XL_LABEL_POSITION.OUTSIDE_END
            dl.font.size=Pt(13)
            dl.font.bold=bool(j)
            dl.font.color.rgb=color(self.a if j else self.m)
            points=[]
            for q,v in enumerate(values):
                xx=20+step*(q+.5)
                yy=base-(v-low)/(high-low)*(base-18)
                if line:
                    points.append(f"{xx},{yy}")
                    code.append(f'<circle cx="{xx}" cy="{yy}" r="8" fill="#{c}"/>')
                else:
                    bw=step*.25
                    xx+=(j-.5)*(bw+9)
                    code.append(f'<rect x="{xx-bw/2}" y="{yy}" width="{bw}" height="{base-yy}" fill="#{c}"/>')
                code.append(f'<text x="{xx}" y="{yy+(40 if line and not j else -18)}" fill="#{self.a if j else self.m}" font-weight="{700 if j else 400}">{v:,}</text>')
            if line:
                code.append(f'<polyline points="{" ".join(points)}" fill="none" stroke="#{c}" stroke-width="5"/>')
        code.append(f'<path d="M0 {base} H{w}" stroke="#{self.r}" stroke-width="2"/>')
        for q,cat in enumerate(categories):
            code.append(f'<text x="{20+step*(q+.5)}" y="{h-13}" fill="#{self.m}">{cat}</text>')
        self.put(sh,f'<svg style="position:absolute;left:{x}px;top:{y}px" viewBox="0 0 {w} {h}" width="{w}" height="{h}" font-size="26" text-anchor="middle" role="img" aria-labelledby="title{self.i} desc{self.i}"><title id="title{self.i}">{self.sub}</title><desc id="desc{self.i}">2025 年与 2026 年数据对比</desc>'+"".join(code)+'</svg>',1.4,True)

    def end(self):
        k=self.k
        self.footer()
        center=k==2
        self.text(100,93,1720,self.label,34,self.a,True,0,"center" if center else "left")
        if k==2:
            self.art("oval",812,140,296,296,"9AB7FF",.4,grad="253993")
            self.art("oval",827,155,266,266,self.bg,.4)
            self.box(806,287,310,158,self.bg)
        if k==0:
            self.art("oval",1545,143,240,240,self.a,1)
            self.box(1660,142,12,244,self.bg)
        if k==4:
            self.art("oval",1533,127,248,248,"BF6D4C",1)
            for j in range(14):
                self.art("line",1288,395+j*8,510,-102+j*3,"818570",1+j*.1,2)
        if k in (1,3,5):
            if k==1: self.box(100,210,52,634,self.a)
            self.text(203 if k==1 else 100,270,800,"一季度先做\n两件事",103,self.ink,True,1)
            self.text(203 if k==1 else 100,648,759,lines(self.sub,15),39,self.m,beat=1)
            for j in range(2):
                yy=245+j*335
                self.box(995,yy,824,4,self.a,j+2)
                self.text(995,yy+50,820,self.data["closing"][2*j],62,self.a,True,j+2)
                self.text(995,yy+177,820,self.data["closing"][2*j+1],36,self.ink,beat=j+2)
            return
        self.text(100,302 if k==2 else 232,1720,self.title,94 if k==2 else 101 if k==4 else 110,self.ink,k!=4,1,"center" if center else "left",self.display)
        self.text(100,476 if k==2 else 440,1720,self.sub,48,self.m,beat=1,align="center" if center else "left")
        for j in range(2):
            x=100+j*886
            self.box(x,659,828,5 if k!=4 else 2,self.a,j+2)
            self.text(x,722,825,self.data["closing"][2*j],47,self.a,True,j+2,"center" if center else "left")
            self.text(x,824,825,self.data["closing"][2*j+1],34,self.ink,beat=j+2,align="center" if center else "left")

    def finish(self):
        # IDs are contiguous on the blank layout. Rendering order is shared by both formats.
        if len(self.s.shapes)!=len(self.nodes):
            raise ValueError("HTML and PPTX object counts differ")
        for delay,dur,ident,fx in self.cues:
            self.nodes[ident-2]=self.nodes[ident-2].replace(' ',f' data-annual="{delay}" data-annual-dur="{dur}" data-graphic="{int(fx!="fade")}" ',1)
        self.slides.append(dict(slide_number=self.i,include_header=False,bg="#"+self.bg,
                                polarity="dark" if self.inverse else "light",html="".join(self.nodes)))
        root=self.s._element
        transition=sample_transition_xml("annual/"+self.slug,self.i)
        root.extend(xml.fromstring(f'<root xmlns:p="{NS["p"]}">{transition}{_timing(self.cues)}</root>'))

    def build(self,out):
        folder=out/self.slug
        folder.mkdir(parents=True,exist_ok=True)
        for i in range(1,15):
            self.start(i)
            if i==1: self.cover()
            elif i==3: self.big()
            elif i==10: self.target()
            elif i==14: self.end()
            else:
                self.header()
                if i==7: self.project()
                elif i==8: self.stores()
                elif i==11: self.growth()
                elif i in (4,12,13): self.table()
                elif i in (5,6): self.chart()
                else: self.list_page()
            self.finish()
        self.prs.save(folder/'report.pptx')
        theme=dict(title=self.data['title'],bg='#'+self.paper,ink='#'+self.dark,accent='#'+self.color,
                   ink_muted='#'+self.gray,motion='refined',progress_bar=False,edition_motion='annual',sample_profile='annual/'+self.slug,
                   global_css=f'body .slide{{font-family:"{SANS}",sans-serif;text-autospace:no-autospace;--annual-style:{self.k};--annual-duration:{self.dur}}}')
        deck_shell.compose_deck_file(self.slides,folder/'index.html',theme=theme,lang='zh-CN')
        thumbnails((folder/'index.html').resolve(),14)
        print(self.slug,flush=True)


def gallery(out,report):
    template=(ASSET/"compare.html").read_text(encoding="utf8")
    page=template.replace("__BOOKS__",json.dumps([s[:2] for s in STYLES],ensure_ascii=False))
    page=page.replace("__PAGES__",json.dumps([r[0] for r in report["pages"]],ensure_ascii=False))
    (out/"index.html").write_text(page,encoding="utf8")
    with ZipFile(out/"Annual-PPTX.zip","w",ZIP_DEFLATED) as z:
        for i,(slug,name,*_) in enumerate(STYLES,1):
            z.write(out/slug/"report.pptx",f"{i:02} {name} · {report['title']}.pptx")


def revision(out, previous, report):
    """Pair two existing builds, keeping offline HTML and PPTX files together."""
    if out.resolve() == previous.resolve():
        raise ValueError("Use a separate output directory to preserve the previous build")
    for slug, *_ in STYLES:
        folder=out/"before"/slug
        folder.mkdir(parents=True, exist_ok=True)
        for filename in ("index.html","report.pptx"):
            copyfile(previous/slug/filename,folder/filename)
    page=(ASSET/"revision.html").read_text(encoding="utf8")
    page=page.replace("__BOOKS__",json.dumps([s[:2] for s in STYLES],ensure_ascii=False))
    page=page.replace("__PAGES__",json.dumps([r[0] for r in report["pages"]],ensure_ascii=False))
    (out/"compare.html").write_text(page,encoding="utf8")


if __name__=="__main__":
    import _runtime_utils as ru
    ru.configure_utf8_stdio()
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir",type=Path,required=True)
    parser.add_argument("--report",type=Path,default=ASSET/"report.json")
    parser.add_argument("--before", type=Path, help="Previous annual sample directory for side-by-side comparison")
    args=parser.parse_args()
    if args.before and args.before.resolve()==args.out_dir.resolve():
        parser.error("--before must differ from --out-dir")
    report=json.loads(args.report.read_text(encoding="utf8"))
    for k in range(6):
        Book(k,report).build(args.out_dir)
    gallery(args.out_dir,report)
    if args.before:
        revision(args.out_dir,args.before,report)
