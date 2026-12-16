"""Cached presentation textures and LED preview meshes (not included in STL)."""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from advanced import polygons, extrude, box, Point
from viewport import smooth_data

def presentation(parts,outline,leds,standoff):
    # Wall image is a spatial illumination approximation, not a photometric solver.
    x0,y0,x1,y1=outline.bounds
    span=max(x1-x0,y1-y0,1); pad=max(span*.23,standoff*4)
    bounds=(x0-pad,y0-pad,x1+pad,y1+pad)
    a,b,c,d=bounds; scale=min(800/max(c-a,d-b),3)
    w,h=max(8,int((c-a)*scale)),max(8,int((d-b)*scale))
    def xy(x,y): return ((x-a)*w/(c-a),(d-y)*h/(d-b))
    mask=Image.new('L',(w,h)); draw=ImageDraw.Draw(mask)
    for p in polygons(outline):
        draw.polygon([xy(x,y) for x,y in p.exterior.coords],fill=255)
        for r in p.interiors: draw.polygon([xy(x,y) for x,y in r.coords],fill=0)
    radius=max(3,standoff*scale*.8)
    spread=mask.filter(ImageFilter.MaxFilter(2*min(31,max(1,int(radius/2)))+1)).filter(ImageFilter.GaussianBlur(radius))
    light=np.asarray(spread,dtype=np.float32)/255
    # LED footprints blended into diffuse rear halo.
    ledmask=Image.new('L',(w,h)); dr=ImageDraw.Draw(ledmask)
    for x,y in leds:
        u,v=xy(x,y); r=max(2,standoff*scale*.45); dr.ellipse((u-r,v-r,u+r,v+r),fill=255)
    spots=np.asarray(ledmask.filter(ImageFilter.GaussianBlur(radius)),dtype=np.float32)/255
    light=np.clip(light*.85+spots*.8,0,1)
    shadow=np.asarray(mask.filter(ImageFilter.GaussianBlur(max(1,radius*.32))),dtype=np.float32)*.65
    def rgba(alpha):
        ar=np.full((h,w,4),255,dtype=np.uint8); ar[:,:,3]=alpha.astype(np.uint8); return np.ascontiguousarray(ar[::-1])
    textures=(rgba(light*255),rgba(shadow))
    zmin=min(a[:,:,2].min() for a in parts.values())
    back=parts.get('03_back')
    z=float(back[:,:,2].max())+.2 if back is not None else float(zmin)+1
    boards=[]; bulbs=[]
    for x,y in leds[:600]:
        boards.append(extrude(box(x-6,y-3,x+6,y+3),z,z+1.4))
        for dx in (-3,3): bulbs.append(extrude(Point(x+dx,y).buffer(1.7,quad_segs=4),z+1.4,z+2.7))
    data={}
    if boards: data['preview_led_board']=smooth_data(np.concatenate(boards)); data['preview_led_lens']=smooth_data(np.concatenate(bulbs))
    return (bounds,float(zmin)-max(1,standoff if zmin>=0 else 1),textures,data,[(x,y,z+2.7) for x,y in leds])

def temperature_rgb(k):
    k=max(2200,min(10000,float(k)))/100
    r=255 if k<=66 else 329.6987*(k-60)**(-.1332)
    g=99.4708*np.log(k)-161.1196 if k<=66 else 288.1222*(k-60)**(-.0755)
    b=255 if k>=66 else 0 if k<=19 else 138.5177*np.log(k-10)-305.0448
    return tuple(np.clip([r,g,b],0,255)/255)
