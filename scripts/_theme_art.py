"""Lightweight native vector signatures. Each layer is a single editable freeform."""
from math import cos, sin, pi
from _quick_profile import mix


def signature(form, x, y, w, h, theme, emit, motion):
    ink, accent, bg = (theme[k] for k in ("ink", "accent", "bg"))
    def paint(paths, color, stage, stroke=0):
        coords, ops = [], []
        for path in paths:
            for op, *points in path:
                xy = [(round(x+a*w), round(y+b*h)) for a,b in zip(points[::2],points[1::2])]
                coords.extend(xy)
                ops.append(op+" ".join(f"{u} {v}" for u,v in xy))
        start = motion(f"art-{stage}",min(u for u,v in coords),min(v for u,v in coords))
        style = f'fill="none" stroke="{color}" stroke-width="{stroke}"' if stroke else f'fill="{color}"'
        emit(f'<path {start} d="{" ".join(ops)}" {style}/>')

    def polygon(*points):
        return [("M",*points[0]), *(("L",*p) for p in points[1:]), ("Z",)]

    def oval(cx,cy,rx,ry,angle=0):
        def pt(a,b):
            return cx+rx*a*cos(angle)-ry*b*sin(angle),cy+rx*a*sin(angle)+ry*b*cos(angle)
        k=.552285
        return [("M",*pt(1,0)), ("C",*pt(1,k),*pt(k,1),*pt(0,1)),
                ("C",*pt(-k,1),*pt(-1,k),*pt(-1,0)), ("C",*pt(-1,-k),*pt(-k,-1),*pt(0,-1)),
                ("C",*pt(k,-1),*pt(1,-k),*pt(1,0)), ("Z",)]

    if form in ("stage","orbit","silk","horizon"):
        for j in range(3):
            curves=[]
            for i in range(12):
                a=(i+12*j)/36
                if form=="orbit":
                    curves.append(oval(.5,.5,.48-a*.16,.42-a*.36,(a-.5)*.6))
                elif form=="stage":
                    curves.append([("M",.06+a*.14,.76),("C",.39,.76-a*1.02,.61,.76-a*1.02,.94-a*.14,.76)])
                elif form=="horizon":
                    curves.append([("M",0,.6+a*.36),("C",.31,.6-a*.56,.53,1.24-a*.35,1,.02+a*.36)])
                else:
                    curves.append([("M",.005,.17+a*.64),("C",.27,1.83-a*.91,.71,-1.25+a*1.21,.995,.74-a*.68)])
            end = ("#9364FC","#FF6689",accent)[j] if form=="silk" else accent
            paint(curves,mix(bg,end,.24+.32*j),j,2 if form!="stage" else 1.5)
    elif form=="sun":
        paint([oval(.55,.38,.335,.335)],mix(accent,"#FA9264",.42),0)
        for j in range(2):
            paint([[("M",.02,.57+i*.017+j*.105),("C",.31,.6+i*.017,.67,.36+j*.31+i*.017,.99,.47+j*.14+i*.017)]
                   for i in range(19)],mix(bg,ink,.5+j*.32),j+1,2)
    elif form in ("alloy","petals","arch"):
        for j in range(3):
            curves=[]
            for i in range(13):
                a=(i+13*j)/39
                if form=="alloy":
                    curves.append(oval(.5,.5,.45,.28,a*pi))
                elif form=="petals":
                    curves.append(oval(.5+.115*cos(a*2*pi),.5+.115*sin(a*2*pi),.37,.16,a*2*pi))
                else:
                    r=.46-a*.24
                    curves.append([("M",.5-r,.95-a*.3),("L",.5-r,.5),
                                   ("C",.5-r,.5-r*1.32,.5+r,.5-r*1.32,.5+r,.5),("L",.5+r,.95)])
            colors={"alloy":["#5F7087","#B5CAE0","#F8FBFF"],"petals":["#EB79A7","#8059CC","#5849A7"],
                    "arch":["#CB9A7D","#B76550",accent]}
            paint(curves,colors[form][j],j,3 if form!="arch" else 2)
    elif form in ("fan","beam"):
        for j in range(3):
            if form=="beam":
                paths=[[("M",.12,.82),("L",.15+.84*i/31,.03+j*.125)] for i in range(32)]
                paint(paths,mix(bg,accent,.25+.29*j),j,2.8)
            else:
                paths=[[("M",.05+i*.017,.94),("L",.55+i*.017,.72-j*.25-i*.006)] for i in range(25)]
                paint(paths,mix(bg,accent,.42+.26*j),j,6)
        if form=="beam":
            paint([oval(.12,.82,.065,.065)],accent,2)
    elif form=="planes":
        for j in range(3):
            a=.66-j*.17
            plane=polygon((.02,a),(.51,a-.235),(.98,a),(.49,a+.235))
            paint([plane],mix(bg,accent,.09+.09*(2-j)),j)
            paint([plane],accent,j,3)
            paint([[("M",.15+i*.034,a-.06-i*.016),("L",.62+i*.034,a+.164-i*.016)]
                   for i in range(10)],mix(bg,accent,.54),j,1.8)
    elif form=="glass":
        for j in range(3):
            a,b=.04+.16*j,.35-.15*j
            tile=polygon((a,b+.1),(a+.56,b),(a+.56,b+.48),(a,b+.58))
            paint([tile],mix(bg,accent,.57-.21*j),j)
            paint([tile],mix(accent,"#5DE3AB",.54),j,4)
            paint([[("M",a+.035,b+.15),("L",a+.49,b+.065)]],"#FFFFFF",j,6)
    elif form=="fold":
        for j in range(3):
            a=.03+j*.22
            paint([polygon((a,.32),(a+.26,.04),(a+.26,.66),(a,.94))],
                  ("#3062EB","#4793FF",accent)[j],j)
            paint([polygon((a,.32),(a+.26,.66),(a,.94))],mix(bg,accent,.13+j*.19),j)
    elif form=="steps":
        for j in range(3):
            a=.06+j*.28
            paint([polygon((a,.9),(a,.65-j*.21),(a+.24,.46-j*.21),(a+.24,.9))],
                  (mix(bg,accent,.3),accent,ink)[j],j)
