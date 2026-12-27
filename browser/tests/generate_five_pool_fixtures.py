"""Generate the five synthetic OCR fixtures using only the project's public templates.
Run on Windows, passing an empty output directory. The test uses Microsoft YaHei.
"""
import argparse
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('output',type=Path)
base=parser.parse_args().output.resolve()
base.mkdir(exist_ok=True,parents=True)
if any(base.iterdir()):
    parser.error('Use an empty fixture directory')
directory=Path(__file__).resolve().parents[2]/'tools/gacha_ocr_prototype/assets'
items=json.loads((directory/'manifest.json').read_text(encoding='utf8'))['characters']
def fixture(slot,title,summary,total,pair,head,events):
    pic=Image.new('RGB',(1000,1180),'#F5F5F5')
    draw=ImageDraw.Draw(pic)
    def text(x,y,s,n=34,anchor='lm',bold=False):
        draw.text((x,y),s,anchor=anchor,font=ImageFont.truetype('C:/Windows/Fonts/msyh'+('bd' if bold else '')+'.ttc',n),fill='#101015')
    text(80,50,'小黑盒',34,bold=True)
    text(840,50,'合成测试',25,'mm')
    y=130
    if summary:
        for j,(lab,amt,p) in enumerate([('限定',20,'1/0'),(summary,total,pair),('武器',100,'4/2')]):
            if summary=='限定' and j==1: lab,amt,p='复刻',30,'1/0'
            x=170+j*325
            text(x,y,lab,35,'mm',True)
            text(x,y+62,str(amt)+'抽',40,'mm',True)
            text(x,y+126,p,32,'mm')
            text(x,y+169,'出卡数',23,'mm')
        y+=255
    text(75,y,title,35,bold=True)
    if head:
        y+=60
        text(75,y,head,32)
    y+=110
    for n,name,rush in events:
        if rush:
            text(50,y-18,'免费十连',29,bold=True)
            y+=65
        if name:
            f=next(item['file'] for item in items if item['name']==name)
            av=Image.open(directory/f).convert('RGBA').resize((78,78))
            pic.paste(av,(75,y-39),av)
        else:
            draw.rectangle((75,y-39,152,y+38),fill='#BABABA')
            text(113,y,'×' if rush else '?',40,'mm',True)
        draw.rounded_rectangle((175,y-29,350+6*n,y+29),7,fill='#FBDB13' if n>15 else '#26DEA2')
        text(191,y,str(n)+'抽',38,bold=True)
        y+=120
    pic.crop((0,0,1000,max(500,y-30))).save(base/(slot+'.png'))
fixture('debut','熔火灼痕','限定',20,'1/0','合计20抽 垫0      产出2580',[(20,'莱万汀',False)])
fixture('reprint','绚丽异彩','复刻',30,'1/0','合计30抽 垫0   同名池已抽30',[(30,'伊冯',False),(10,None,True)])
fixture('celebration','辉光庆典','庆典',132,'2','合计132抽 垫0',[(70,'艾尔黛拉',False),(62,'骏卫',False),(10,None,True)])
fixture('standard','2026年',None,209,'','',[(3,None,False),(10,'黎风',False),(9,'别礼',False),(69,'骏卫',False),(50,'余烬',False),(68,'艾尔黛拉',False)])
fixture('beginner','2026年',None,40,'','',[(40,'艾尔黛拉',False)])
