"""Original Oxygen informational category icons, not publisher logos.

Offline, deterministic, bounded, no font assets or downloads. Both trees
receive identical bytes for unified guest and standalone local deployments.
"""
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
COLORS = {
    'featured': ('#f7e7bd', '#885a16'), 'new-and-noteworthy': ('#fbe4dd', '#a24737'),
    'small-business': ('#dbf0e1', '#296b43'), 'real-estate': ('#e7e8fa', '#5356a0'),
    'productivity': ('#e4ecfb', '#385ca0'), 'creativity': ('#f1e1f6', '#87429b'),
    'developer-tools': ('#dceef0', '#2a6f77'), 'sales-curated': ('#f8e6d8', '#8e4828'),
    'marketing': ('#f7dde9', '#963a64'), 'legal': ('#e4e5ed', '#4d5478'),
    'accounting': ('#e6f0d8', '#486a28'), 'business-and-operations': ('#dfe9ec', '#3e6978'),
    'data-and-analytics': ('#dcecf9', '#2b628b'), 'communication': ('#e3e7fb', '#4b57a3'),
    'education-and-research': ('#eee7d9', '#73592f'), 'scientific-research': ('#e0f1eb', '#2b785f'),
    'security': ('#dce7ed', '#415e70'), 'finance': ('#dfeee1', '#306b49'),
    'healthcare': ('#fce2df', '#a54646'), 'travel': ('#e3edf8', '#426687'),
    'other': ('#efedf0', '#625d6b'),
}

def render(slug, background, ink):
    im = Image.new('RGBA', (128, 128), (0,0,0,0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((4, 4, 124, 124), radius=29, fill=background)
    def line(points): d.line(points, fill=ink, width=6, joint='curve')
    def box(b, r=7): d.rounded_rectangle(b, radius=r, outline=ink, width=6)
    def circ(b): d.ellipse(b, outline=ink, width=6)
    if slug == 'featured':
        line([(64,25),(76,50),(102,55),(83,74),(87,100),(64,87),(41,100),(45,74),(26,55),(52,50),(64,25)])
    elif slug == 'new-and-noteworthy':
        line([(64,22),(73,52),(102,64),(73,74),(64,105),(54,74),(25,64),(54,52),(64,22)])
    elif slug in {'small-business','business-and-operations'}:
        box((30,43,98,98));box((49,27,79,43));line([(31,65),(97,65)]);box((57,59,71,72),3)
    elif slug == 'real-estate':
        line([(25,58),(64,28),(103,58)]);box((36,56,92,99),3);line([(55,99),(55,75),(73,75),(73,99)])
    elif slug == 'productivity':
        box((34,28,94,101));line([(45,50),(51,56),(61,44)]);line([(68,50),(82,50)]);line([(45,76),(51,82),(61,70)]);line([(68,76),(82,76)])
    elif slug == 'creativity':
        circ((28,28,100,100));line([(45,76),(76,45)]);circ((42,42,56,56));circ((72,72,86,86))
    elif slug == 'developer-tools':
        line([(49,40),(25,64),(49,88)]);line([(79,40),(103,64),(79,88)]);line([(70,35),(58,93)])
    elif slug in {'sales-curated','data-and-analytics'}:
        line([(30,31),(30,99),(102,99)]);box((42,70,55,92),2);box((65,52,78,92),2);box((88,34,101,92),2)
    elif slug == 'marketing':
        line([(33,54),(54,54),(96,32),(96,91),(54,70),(33,70),(33,54)]);line([(42,70),(49,97),(63,97),(55,70)])
    elif slug == 'legal':
        line([(64,25),(64,100),(35,100),(93,100)]);line([(35,37),(93,37)]);line([(43,39),(26,69),(60,69),(43,39)]);line([(85,39),(68,69),(102,69),(85,39)])
    elif slug == 'accounting':
        box((35,26,93,101));box((46,38,82,52),2)
        for y in (65,83):
            for x in (49,64,79): circ((x-3,y-3,x+3,y+3))
    elif slug == 'communication':
        box((27,29,101,82),12);line([(43,82),(43,101),(65,82)])
        for x in (45,64,83): circ((x-3,52,x+3,58))
    elif slug == 'education-and-research':
        line([(64,39),(36,31),(26,36),(26,94),(40,90),(64,99),(88,90),(102,94),(102,36),(92,31),(64,39),(64,99)])
    elif slug == 'scientific-research':
        line([(49,28),(79,28),(73,28),(73,57),(96,91),(92,100),(36,100),(32,91),(55,57),(55,28)]);line([(44,77),(84,77)]);circ((58,84,69,95))
    elif slug == 'security':
        line([(64,26),(100,40),(96,76),(86,91),(64,105),(42,91),(32,76),(28,40),(64,26)]);line([(47,66),(58,77),(81,52)])
    elif slug == 'finance':
        circ((27,27,101,101));line([(41,84),(54,71),(65,76),(87,48),(87,62)]);line([(72,48),(87,48)])
    elif slug == 'healthcare':
        line([(25,62),(42,62),(51,41),(65,84),(77,53),(85,62),(103,62)])
        box((23,26,105,102),12)
    elif slug == 'travel':
        circ((27,27,101,101));line([(64,28),(64,100)]);line([(28,64),(100,64)]);d.ellipse((45,27,83,101),outline=ink,width=5)
    else:
        for x,y in ((43,43),(85,43),(43,85),(85,85)): box((x-11,y-11,x+11,y+11),5)
    return im.resize((64,64),Image.Resampling.LANCZOS)

def main():
    for slug,(background,ink) in COLORS.items():
        im = render(slug, background, ink)
        for folder in ('guest/before-login/assets/plugin-category-icons','web/icons/plugin-category-icons'):
            dest=ROOT/folder/f'{slug}.png';dest.parent.mkdir(parents=True,exist_ok=True)
            im.save(dest,format='PNG',optimize=True)

if __name__=='__main__': main()
