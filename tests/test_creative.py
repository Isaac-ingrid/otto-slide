"""Creative themes share a story and keep text independent of the artwork."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from _brief import CREATIVE, paginate, route
from _reading_motion import reading_cues, page_transition
from _quick_profile import apply_brand
from _pptx_copy_gate import check_copy
import quick_start as quick


class CreativeThemeTests(unittest.TestCase):
    def test_names_and_scene(self):
        for key, entry in CREATIVE.items():
            self.assertEqual(route("", theme=entry["title"])["themes"], [key])
            self.assertEqual(route("使用"+entry["title"])["themes"], [key])
        self.assertEqual(route("新品发布会", style="创意")["themes"], ["liquid-chrome"])
        self.assertEqual(route("旅行", style="创意")["themes"], ["sunset-story"])
        self.assertEqual(route("年终述职")["themes"], ["swiss"])
        self.assertEqual(len(route("项目汇报",compare=True)["themes"]), 3)

    def test_same_story_and_native_targets(self):
        plan = route("",style="创意",compare=True,motion="标准")
        self.assertEqual(set(plan["themes"]), set(CREATIVE))
        sample = (ROOT/"assets/themes/creative/night-library.md").read_text("utf8")
        pages, _ = paginate("",sample,plan)
        plan["pages"] = pages
        self.assertEqual([p["layout"] for p in pages],
                         ["cover","metric","trend","ledger","ledger","table","ledger","focus"])
        entrances = set()
        for key in plan["themes"]:
            theme = quick.design(key,"标准")
            apply_brand(theme,{})
            for i,page in enumerate(pages,1):
                anchors = {}
                result = quick.slide(page,i,len(pages),plan,key,theme,anchors)
                html = result["html"]
                self.assertIn(page["title"].split()[0],html)
                self.assertTrue(set(anchors.values()) <= reading_cues(page,key,460).keys())
                self.assertEqual(page_transition(page,key,0),("none",0))
                if i==1:
                    self.assertIn('data-pptx-layer="behind-title"',html)
                    self.assertIn("art",anchors.values())
                    entrances.add(html.split('class="creative-art"')[1].split('data-anim="')[1].split('"')[0])
                if i==6:
                    self.assertIn("<table ",html)
        self.assertEqual(len(entrances),4)

    def test_new_content_and_static_mode(self):
        for key in CREATIVE:
            plan = route("",theme=key,motion="无")
            pages,_=paginate("","# 山间小店\n秋季菜单\n## 本季到店 899人次\n周末客流上升。",plan)
            plan["pages"]=pages
            theme=quick.design(key,"无")
            apply_brand(theme,{})
            out=quick.slide(pages[0],1,2,plan,key,theme,{})["html"]
            self.assertIn("山间小店",out)
            self.assertNotIn("图书馆",out)
            self.assertNotIn("data-anim-delay",out)

    def test_chart_labels_count_as_individual_text_units(self):
        html='<section class="slide" data-slide="1"><p>468</p><p>3 月</p></section>'
        self.assertFalse(check_copy(html,[{"chart_labels":["468","3 月"]}],None)["missing"])
        self.assertTrue(check_copy(html,[{"chart_labels":["46","8","3 月"]}],None)["missing"])

    def test_light_loops_respect_motion_and_user_replacements(self):
        from _creative import _image
        from _pptx_parts import bind_slide_media
        def picture(name, mode):
            return {"kind":"image","light_trail":mode,"src":"data:image/png;base64,"+_image(name)}
        pictures = [picture("knot","knot"), picture("wave","wave"), picture("knot","knot"),
                    picture("stack","knot"), picture("knot","")]
        registry = bind_slide_media([{"elements":pictures}], ROOT)
        self.assertEqual([p["_media_rec"]["ext"] for p in pictures], ["gif","gif","gif","png","png"])
        self.assertEqual(len(registry.items),4)
        for item in registry.items[:2]:
            self.assertTrue(item["blob"].startswith(b"GIF89a"))
            self.assertIn(b"NETSCAPE2.0",item["blob"][:1024])
        for motion in ("标准","无"):
            plan=route("",theme="幻彩光轨",motion=motion)
            plan["pages"],_=paginate("","# 标题\n## 说明\n正文",plan)
            theme=quick.design("light-trails",motion)
            apply_brand(theme,{})
            slide=quick.slide(plan["pages"][0],1,2,plan,"light-trails",theme,{})
            self.assertEqual('data-light-trail="knot"' in slide["html"],motion!="无")

    def test_layered_collage_and_native_settle(self):
        from _creative import PRESS, PAPERS
        from _edition_timing import _timing, NS
        from xml.etree import ElementTree as ET
        plan = route("",theme=PRESS,motion="标准")
        plan["pages"],_ = paginate("","# 唱片与相纸\n## 结尾\n落款",plan)
        theme = quick.design(PRESS,plan["motion"])
        apply_brand(theme,{})
        anchors = {}
        html = quick.slide(plan["pages"][0],1,2,plan,PRESS,theme,anchors)["html"]
        self.assertEqual(html.count('class="creative-art"'),6)
        cues = reading_cues(plan["pages"][0],PRESS,460)
        layers = ["art" if n=="dots" else n for n,*_ in PAPERS]
        self.assertTrue(set(layers)<=set(anchors.values()))
        self.assertEqual(sorted(layers,key=lambda n:cues[n].start),layers)
        native = _timing([(cues[n].start,cues[n].duration,str(i+2),cues[n].effect)
                          for i,n in enumerate(layers)])
        wrapper = '<root xmlns:p="'+NS['p']+'" xmlns:a="'+NS['a']+'">'+native+'</root>'
        root = ET.fromstring(wrapper)
        self.assertEqual(len(root.findall(".//p:animRot",NS)),2)
        self.assertEqual(len(root.findall(".//p:animMotion",NS)),2)
        ids = [node.get("id") for node in root.findall(".//p:cTn",NS)]
        self.assertEqual(len(ids),len(set(ids)))

    def test_daylight_and_reflections_only_on_illustrated_pages(self):
        from _creative import SUN, METAL
        sample=(ROOT/"assets/themes/creative/night-library.md").read_text("utf8")
        for key,names in [(SUN,["sky","city",None,None,"city",None,None,"sky"]),
                          (METAL,["stack",None,None,None,None,None,"stack","stack"])]:
            for motion in ("标准","无"):
                plan=route("",theme=key,motion=motion)
                plan["pages"],_=paginate("",sample,plan)
                theme=quick.design(key,motion)
                apply_brand(theme,{})
                for n,(page,name) in enumerate(zip(plan["pages"],names,strict=True),1):
                    html=quick.slide(page,n,8,plan,key,theme,{})["html"]
                    if name and motion!="无":
                        self.assertIn(f'data-light-trail="{name}"',html)
                    else:
                        self.assertNotIn('data-light-trail=',html)
