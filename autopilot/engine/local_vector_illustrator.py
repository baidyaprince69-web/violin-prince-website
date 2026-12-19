"""No-network, deterministic 2D editorial illustration plates for Violin Prince."""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont

WIDTH, HEIGHT = 1024, 1792
RENDERER_VERSION = "violin-prince-vector-illustrator-v2"
MODES = {
    "macro_illustration", "mechanism_illustration", "internal_anatomy_illustration",
    "violin_internal_cutaway", "vibrato_fingerboard", "vibrato_spectrum",
    "quantization_steps", "melody_triad", "melody_neighbor", "waveform", "melody_map", "comparison", "cover_performance",
}
NAVY = (7, 17, 31)
NAVY_MID = (11, 31, 47)
TEAL = (54, 119, 124)
TEAL_LIGHT = (114, 176, 169)
GOLD = (184, 139, 70)
GOLD_LIGHT = (226, 190, 122)
IVORY = (226, 211, 178)
WOOD = (156, 105, 61)
WOOD_DARK = (78, 52, 37)


def _background(transparent: bool = False) -> Image.Image:
    if transparent:
        return Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    image = Image.new("RGB", (WIDTH, HEIGHT))
    draw = ImageDraw.Draw(image)
    for y in range(HEIGHT):
        t = y / (HEIGHT - 1)
        color = tuple(int(NAVY[i] * (1 - t) + NAVY_MID[i] * t) for i in range(3))
        draw.line((0, y, WIDTH, y), fill=color)
    glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((100, 250, 930, 1300), fill=(*TEAL, 86))
    image = Image.alpha_composite(image.convert("RGBA"), glow.filter(ImageFilter.GaussianBlur(150)))
    frame = ImageDraw.Draw(image, "RGBA")
    frame.rounded_rectangle((28, 28, WIDTH - 28, HEIGHT - 28), radius=30,
                            outline=(*GOLD_LIGHT, 105), width=2)
    frame.rounded_rectangle((45, 45, WIDTH - 45, HEIGHT - 45), radius=22,
                            outline=(*GOLD_LIGHT, 36), width=1)
    for y in range(90, HEIGHT - 80, 84):
        frame.line((60, y, WIDTH - 60, y), fill=(*GOLD_LIGHT, 12), width=1)
    return image


def _curve(p0, p1, p2, p3, steps=28):
    points = []
    for i in range(steps + 1):
        t = i / steps
        u = 1 - t
        x = u**3*p0[0] + 3*u*u*t*p1[0] + 3*u*t*t*p2[0] + t**3*p3[0]
        y = u**3*p0[1] + 3*u*u*t*p1[1] + 3*u*t*t*p2[1] + t**3*p3[1]
        points.append((round(x), round(y)))
    return points


def _path(start, segments):
    result, current = [start], start
    for c1, c2, end in segments:
        part = _curve(current, c1, c2, end)
        result.extend(part[1:])
        current = end
    return result


def _draw_violin(image: Image.Image, center=(512, 1050), scale=1.0, angle=0.0):
    layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    ox, oy = center
    a = math.radians(angle)

    def tr(x, y):
        dx, dy = (x - 512) * scale, (y - 900) * scale
        return (round(ox + dx * math.cos(a) - dy * math.sin(a)),
                round(oy + dx * math.sin(a) + dy * math.cos(a)))

    def mapped(points):
        return [tr(x, y) for x, y in points]

    def box(p1, p2):
        return (min(p1[0], p2[0]), min(p1[1], p2[1]),
                max(p1[0], p2[0]), max(p1[1], p2[1]))

    body = _path((512, 560), [
        ((450, 530), (360, 535), (337, 600)),
        ((305, 680), (356, 753), (399, 774)),
        ((350, 812), (342, 895), (358, 975)),
        ((382, 1085), (444, 1150), (512, 1166)),
        ((580, 1150), (642, 1085), (666, 975)),
        ((682, 895), (674, 812), (625, 774)),
        ((668, 753), (719, 680), (687, 600)),
        ((664, 535), (574, 530), (512, 560)),
    ])
    shadow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).polygon([(x+15, y+22) for x, y in mapped(body)],
                                  fill=(0, 0, 0, 110))
    layer.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(20)))
    d = ImageDraw.Draw(layer, "RGBA")
    d.polygon(mapped(body), fill=(*IVORY, 255), outline=(*GOLD_LIGHT, 255), width=9)
    d.line(mapped(body + [body[0]]), fill=(*WOOD_DARK, 220), width=4, joint="curve")

    inner = [(512,585),(430,565),(370,625),(395,740),(380,845),(395,980),
             (450,1095),(512,1120),(574,1095),(629,980),(644,845),(629,740),
             (654,625),(594,565),(512,585)]
    d.line(mapped(inner), fill=(121, 91, 59, 165), width=4, joint="curve")
    for y, width in ((650, 100), (690, 125), (1040, 110), (1073, 85)):
        grain = _curve((512-width, y), (512-width*.35, y-14),
                       (512+width*.35, y+12), (512+width, y))
        d.line(mapped(grain), fill=(163, 124, 77, 65), width=2)

    f_holes = [
        _path((424,760), [((440,790),(400,815),(414,842)),
                          ((426,865),(434,878),(416,900)),
                          ((399,922),(405,940),(411,954))]),
        _path((600,760), [((584,790),(624,815),(610,842)),
                          ((598,865),(590,878),(608,900)),
                          ((625,922),(619,940),(613,954))]),
    ]
    for hole in f_holes:
        d.line(mapped(hole), fill=(43, 34, 29, 255), width=10, joint="curve")
    for x, y in ((424,760),(411,954),(600,760),(613,954)):
        cx, cy = tr(x, y)
        d.ellipse((cx-7, cy-7, cx+7, cy+7), fill=(43, 34, 29, 255))

    neck = [(473,560),(468,335),(479,190),(545,190),(556,335),(551,560)]
    fingerboard = [(487,560),(484,315),(492,180),(532,180),(540,315),(537,560)]
    d.polygon(mapped(neck), fill=(65,48,42,255), outline=(*GOLD_LIGHT,255), width=5)
    d.polygon(mapped(fingerboard), fill=(35,32,31,255), outline=(110,86,62,255), width=4)
    scroll = _path((480,190), [
        ((470,150),(448,122),(461,91)), ((474,58),(498,53),(512,75)),
        ((531,52),(557,60),(565,91)), ((578,121),(554,151),(544,190))
    ])
    d.line(mapped(scroll), fill=(*GOLD_LIGHT,255), width=10, joint="curve")
    spiral = _path((512,89), [((536,83),(552,101),(537,116)),
                              ((523,129),(504,119),(511,105))])
    d.line(mapped(spiral), fill=(111,79,52,255), width=5, joint="curve")

    for side in (-1, 1):
        for y in (115, 155, 195, 235):
            x = 512 + side * 56
            p1, p2 = tr(x, y), tr(x + side * 38, y)
            d.line((p1, p2), fill=(65,45,35,255), width=8)
            ex, ey = p2
            d.ellipse((ex-11,ey-11,ex+11,ey+11), fill=(*GOLD_LIGHT,255),
                      outline=(68,48,36,255), width=3)

    bridge = [(470,940),(480,900),(495,888),(512,890),(529,888),(544,900),
              (554,940),(540,953),(525,947),(512,950),(499,947),(484,953)]
    d.polygon(mapped(bridge), fill=(168,126,76,255), outline=(61,42,31,255), width=5)
    d.line(mapped([(483,918),(512,910),(541,918)]), fill=(238,210,153,255), width=4)
    tail = [(490,950),(480,1080),(500,1110),(512,1115),(524,1110),(544,1080),(534,950)]
    d.polygon(mapped(tail), fill=(55,42,37,255), outline=(*GOLD,255), width=4)

    # The number and placement of strings are fixed: exactly four.
    for x in (494, 506, 518, 530):
        line = mapped([(x,150),(x-2,340),(x-2,560),(x,760),(x+1,940),(x,1090)])
        d.line(line, fill=(231,218,188,225), width=3)
        d.line(line, fill=(247,236,209,125), width=1)
    image.alpha_composite(layer)


def _macro(transparent: bool = False):
    """A deliberate close crop of the violin's lower bout, bridge and four strings."""
    image = _background(transparent=transparent)
    d = ImageDraw.Draw(image, "RGBA")
    d.ellipse((100,240,924,1280), outline=(211,171,105,64), width=4)
    d.ellipse((155,300,869,1220), outline=(211,171,105,30), width=2)
    # The larger scale crops the scroll and centres the bridge/string contact area.
    _draw_violin(image, center=(512,940), scale=1.58, angle=-2)
    d = ImageDraw.Draw(image, "RGBA")
    for radius in (115,170,230,295):
        d.arc((512-radius,945-radius*.28,512+radius,945+radius*.28),
              190,350,fill=(215,170,94,118),width=3)
    d.line((115,1485,909,1485),fill=(217,183,119,105),width=2)
    return image


def _mechanism(transparent: bool = False):
    """Show a violin soundboard in profile with four correctly oriented strings over one bridge."""
    image = _background(transparent=transparent)
    d = ImageDraw.Draw(image, "RGBA")

    # Upright violin top plate: the strings run along its length, bridge across its width.
    plate = _path((512,250), [
        ((330,205),(172,338),(174,570)),
        ((176,765),(295,882),(350,980)),
        ((300,1130),(345,1455),(512,1545)),
        ((679,1455),(724,1130),(674,980)),
        ((729,882),(848,765),(850,570)),
        ((852,338),(694,205),(512,250)),
    ])
    d.polygon(plate,fill=(214,194,155,255),outline=(*GOLD_LIGHT,255),width=8)
    d.line(plate+[plate[0]],fill=(104,77,48,190),width=4,joint="curve")

    # Longitudinal wood grain, kept subtle so the bridge remains the focal point.
    for x in range(295,750,28):
        pts = [(x+round(12*math.sin(y/180)),y) for y in range(390,1430,12)]
        d.line(pts,fill=(143,105,68,48),width=2)

    # Two f-hole hints anchor the illustration as a violin soundboard.
    left_hole = _path((350,720),[
        ((390,770),(330,830),(352,895)),
        ((370,950),(365,1000),(342,1050)),
    ])
    right_hole = _path((674,720),[
        ((634,770),(694,830),(672,895)),
        ((654,950),(659,1000),(682,1050)),
    ])
    d.line(left_hole,fill=(57,43,34,255),width=14,joint="curve")
    d.line(right_hole,fill=(57,43,34,255),width=14,joint="curve")

    # One arched maple bridge spans across the four longitudinal strings.
    bridge = _path((330,885),[
        ((370,850),(425,812),(512,805)),
        ((599,812),(654,850),(694,885)),
        ((684,951),(659,1010),(637,1080)),
        ((600,1110),(572,1080),(548,1050)),
        ((532,1032),(492,1032),(476,1050)),
        ((448,1080),(420,1110),(383,1080)),
        ((361,1010),(340,951),(330,885)),
    ])
    d.polygon(bridge,fill=(166,116,66,255),outline=(56,39,30,255),width=7)
    d.line(_curve((365,892),(430,820),(590,820),(659,892)),
           fill=(238,201,139,255),width=5,joint="curve")
    # Dark bridge heart and cut-out windows are geometric and symmetrical.
    d.polygon([(477,911),(493,874),(512,861),(531,874),(547,911),
               (539,967),(525,991),(512,976),(499,991),(485,967)],
              fill=(49,39,32,255),outline=(218,172,105,255),width=4)
    d.ellipse((494,900,506,912),fill=(226,190,122,230))
    d.ellipse((518,900,530,912),fill=(226,190,122,230))
    d.line([(394,1068),(386,1170)],fill=(102,68,42,255),width=17)
    d.line([(630,1068),(638,1170)],fill=(102,68,42,255),width=17)

    # Exactly four strings travel vertically across the bridge and the soundboard.
    string_x = (476, 500, 524, 548)
    for x in string_x:
        d.line([(x,335),(x,1430)],fill=(66,52,39,210),width=6)
        d.line([(x-1,335),(x-1,1430)],fill=(248,232,193,255),width=2)

    # Gentle transverse oscillation around the second string, not around the whole bridge.
    for amplitude, alpha in ((7,185),(14,120),(21,70)):
        points = []
        for y in range(520,790,4):
            x = 500 + amplitude*math.sin((y-520)/270*math.pi*5)
            points.append((round(x),y))
        d.line(points,fill=(221,170,88,alpha),width=4,joint="curve")

    # Direction cues radiate from the contact point into the wooden top plate.
    for radius in (105,165,230):
        d.arc((512-radius,570-radius*.48,512+radius,570+radius*.48),
              198,342,fill=(104,172,166,105),width=3)
    return image


def _internal_anatomy(transparent: bool = False):
    """Schematic interior plan and section showing the bass bar and soundpost."""
    image = _background(transparent=transparent)
    d = ImageDraw.Draw(image, "RGBA")

    # Upper view: looking down at the inside of the removed spruce top plate.
    # Scroll end is at the top; tailpiece end is at the bottom.
    body = _path((512, 230), [
        ((395, 198), (290, 252), (256, 355)),
        ((224, 452), (262, 520), (340, 548)),
        ((298, 600), (288, 684), (316, 752)),
        ((356, 854), (430, 925), (512, 942)),
        ((594, 925), (668, 854), (708, 752)),
        ((736, 684), (726, 600), (684, 548)),
        ((762, 520), (800, 452), (768, 355)),
        ((734, 252), (629, 198), (512, 230)),
    ])
    shadow = [(x + 12, y + 17) for x, y in body]
    d.polygon(shadow, fill=(0, 0, 0, 78))
    d.polygon(body, fill=(91, 58, 39, 235), outline=(*GOLD_LIGHT, 240))
    d.line(body + [body[0]], fill=(239, 213, 170, 150), width=5, joint="curve")

    # Inner edge and light longitudinal grain identify the plate as spruce.
    inner = [(512, 254), (414, 238), (315, 312), (286, 404),
             (350, 530), (329, 635), (367, 775), (435, 883),
             (512, 906), (589, 883), (653, 775), (695, 635),
             (674, 530), (738, 404), (709, 312), (610, 238), (512, 254)]
    d.line(inner, fill=(220, 181, 126, 135), width=4, joint="curve")
    for y in range(350, 840, 70):
        d.line((390, y, 634, y + 8), fill=(222, 182, 126, 42), width=3)

    # Paired f-hole openings, shown as dark cut-outs in the spruce plate.
    left_f = _path((392, 430), [
        ((416, 458), (374, 490), (388, 525)),
        ((405, 555), (402, 580), (384, 612)),
    ])
    right_f = _path((632, 430), [
        ((608, 458), (650, 490), (636, 525)),
        ((619, 555), (622, 580), (640, 612)),
    ])
    d.line(left_f, fill=(27, 24, 22, 255), width=17, joint="curve")
    d.line(right_f, fill=(27, 24, 22, 255), width=17, joint="curve")
    for x, y in ((392, 430), (384, 612), (632, 430), (640, 612)):
        d.ellipse((x - 6, y - 6, x + 6, y + 6), fill=(226, 190, 122, 220))

    # The bridge crosses the strings. Its two feet sit on the top plate.
    bridge_y = 585
    d.rounded_rectangle((336, bridge_y - 13, 688, bridge_y + 13),
                        radius=12, fill=(181, 129, 76, 255),
                        outline=(244, 207, 144, 255), width=5)
    d.rounded_rectangle((400, bridge_y - 28, 447, bridge_y + 28),
                        radius=9, fill=(211, 165, 105, 255),
                        outline=(73, 47, 31, 255), width=4)
    d.rounded_rectangle((577, bridge_y - 28, 624, bridge_y + 28),
                        radius=9, fill=(211, 165, 105, 255),
                        outline=(73, 47, 31, 255), width=4)
    for x in (458, 494, 530, 566):
        d.line((x, 310, x, 864), fill=(239, 224, 192, 190), width=3)

    # Bass bar: long spruce brace on the G side, lengthwise under the bass foot.
    d.rounded_rectangle((399, 386, 442, 844), radius=18,
                        fill=(175, 122, 74, 255),
                        outline=(247, 205, 137, 255), width=5)
    d.line((411, 410, 411, 818), fill=(245, 212, 159, 165), width=4)
    d.line((429, 410, 429, 818), fill=(83, 53, 36, 135), width=3)
    d.ellipse((397, 564, 444, 608), outline=(255, 223, 167, 220), width=4)

    # Soundpost: end-grain circle just behind the E-side bridge foot.
    # It is not glued; in section it is shown as a fitted post between the plates.
    d.ellipse((591, 608, 655, 672), fill=(30, 74, 75, 255),
              outline=(163, 221, 205, 255), width=6)
    d.ellipse((605, 622, 641, 658), fill=(212, 191, 145, 255),
              outline=(246, 226, 181, 255), width=3)
    d.ellipse((617, 634, 629, 646), fill=(63, 47, 34, 255))
    d.arc((575, 592, 671, 688), 195, 345, fill=(126, 201, 187, 170), width=4)

    # Two slim leaders carry the marked locations into the lower cross-section.
    d.line([(420, 862), (420, 1002), (390, 1038)],
           fill=(233, 184, 117, 190), width=5)
    d.line([(624, 686), (700, 930), (646, 1038)],
           fill=(126, 201, 187, 190), width=5)

    # Lower view: simplified cross-section through the body near the bridge.
    # Arched top and back plates are kept separate; ribs connect their edges.
    top_curve = _curve((244, 1198), (340, 1072), (684, 1072), (780, 1198), 72)
    back_curve = _curve((244, 1510), (340, 1620), (684, 1620), (780, 1510), 72)
    d.line(top_curve, fill=(226, 192, 143, 255), width=34, joint="curve")
    d.line(back_curve, fill=(162, 112, 75, 255), width=34, joint="curve")
    d.line(top_curve, fill=(255, 227, 177, 235), width=5, joint="curve")
    d.line(back_curve, fill=(221, 173, 119, 190), width=4, joint="curve")

    # Ribs and interior cavity edge.
    d.line((244, 1198, 244, 1510), fill=(118, 78, 52, 255), width=28)
    d.line((780, 1198, 780, 1510), fill=(118, 78, 52, 255), width=28)
    d.line((262, 1222, 262, 1488), fill=(230, 187, 133, 145), width=4)
    d.line((762, 1222, 762, 1488), fill=(230, 187, 133, 145), width=4)

    # A restrained bridge profile rests on the arched top plate.
    bridge_profile = [
        (438, 1100), (448, 1058), (471, 1028), (500, 1007),
        (524, 1007), (553, 1028), (576, 1058), (586, 1100),
        (566, 1104), (548, 1082), (476, 1082), (458, 1104),
    ]
    d.polygon(bridge_profile, fill=(181, 129, 76, 255),
              outline=(255, 215, 156, 255))
    d.line((452, 1091, 572, 1091), fill=(64, 45, 32, 190), width=4)

    # Bass bar is attached to the inside of the top plate under the G-side foot.
    d.polygon([(366, 1130), (433, 1112), (450, 1168), (382, 1186)],
              fill=(178, 126, 76, 255), outline=(245, 204, 143, 255))
    d.line((383, 1143, 427, 1130), fill=(255, 221, 171, 190), width=4)

    # Soundpost stands between the inside faces of the top and back plates.
    # The slightly offset location is represented in the upper plan view.
    d.line((644, 1132, 644, 1558), fill=(67, 51, 37, 100), width=38)
    d.line((638, 1134, 638, 1556), fill=(184, 132, 82, 255), width=26)
    d.ellipse((623, 1117, 653, 1147), fill=(217, 173, 119, 255),
              outline=(255, 225, 173, 255), width=4)
    d.ellipse((623, 1542, 653, 1572), fill=(150, 104, 69, 255),
              outline=(225, 184, 130, 255), width=4)

    # Soft vibration arcs distinguish the structural support from decoration.
    for radius in (62, 100, 140):
        d.arc((644-radius, 1260-radius*.36, 644+radius, 1260+radius*.36),
              195, 345, fill=(115, 190, 178, 125), width=4)
    d.arc((390, 1195, 520, 1288), 195, 345,
          fill=(234, 187, 122, 115), width=4)
    return image


def _violin_internal_cutaway(transparent: bool = False):
    """Show the bass bar and soundpost in plan and bridge-line cross-section."""
    image = _background(transparent=transparent)
    d = ImageDraw.Draw(image, "RGBA")
    title_font = ImageFont.load_default(size=46)
    label_font = ImageFont.load_default(size=34)
    note_font = ImageFont.load_default(size=27)
    small_font = ImageFont.load_default(size=23)

    d.text((82, 62), "VIOLIN INTERNAL CUTAWAY", font=title_font, fill=(*IVORY, 255))
    d.text((84, 125), "INTERNAL PLAN - TOP PLATE REMOVED", font=note_font, fill=(*TEAL_LIGHT, 255))
    d.text((88, 188), "G / BASS SIDE", font=small_font, fill=(*GOLD_LIGHT, 255))
    d.text((745, 188), "E / TREBLE SIDE", font=small_font, fill=(*GOLD_LIGHT, 255))

    # Internal plan. The neck end is at the top; the tailpiece end is at the bottom.
    body = _path((512, 250), [
        ((390, 210), (270, 252), (250, 420)),
        ((230, 520), (295, 578), (318, 670)),
        ((252, 790), (258, 938), (386, 1045)),
        ((438, 1092), (476, 1120), (512, 1125)),
        ((548, 1120), (586, 1092), (638, 1045)),
        ((766, 938), (772, 790), (706, 670)),
        ((729, 578), (794, 520), (774, 420)),
        ((754, 252), (634, 210), (512, 250)),
    ])
    d.polygon(body, fill=(12, 33, 45, 225))
    d.line(body + [body[0]], fill=(*GOLD_LIGHT, 245), width=12, joint="curve")
    d.line(body + [body[0]], fill=(90, 119, 111, 180), width=3, joint="curve")

    # Blocks and ribs make clear that this is the hollow body, not an exterior front view.
    d.rounded_rectangle((468, 258, 556, 314), radius=12,
                        fill=(115, 82, 55, 245), outline=(*GOLD_LIGHT, 230), width=4)
    d.rounded_rectangle((468, 1060, 556, 1112), radius=12,
                        fill=(115, 82, 55, 245), outline=(*GOLD_LIGHT, 230), width=4)
    for x, y in ((286, 586), (698, 586), (292, 898), (692, 898)):
        d.rounded_rectangle((x-17, y-25, x+17, y+25), radius=7,
                            fill=(116, 82, 58, 215), outline=(226, 190, 122, 150), width=3)

    # F-hole outlines are shown as top-plate reference marks above the open cavity.
    left_f = _path((365, 560), [
        ((399, 612), (342, 672), (358, 730)),
        ((378, 782), (372, 833), (344, 882)),
    ])
    right_f = _path((659, 560), [
        ((625, 612), (682, 672), (666, 730)),
        ((646, 782), (652, 833), (680, 882)),
    ])
    d.line(left_f, fill=(226, 211, 178, 190), width=14, joint="curve")
    d.line(right_f, fill=(226, 211, 178, 190), width=14, joint="curve")

    # Four strings run lengthwise. Their left-to-right order is G-D-A-E.
    for x in (450, 490, 534, 574):
        d.line((x, 310, x, 1000), fill=(226, 211, 178, 120), width=4)
        d.line((x-1, 310, x-1, 1000), fill=(255, 242, 210, 220), width=1)

    # The bass bar is glued lengthwise beneath the G-side portion of the top plate.
    bass_bar = [(365, 392), (405, 376), (430, 918), (394, 936)]
    d.polygon(bass_bar, fill=(176, 116, 64, 250), outline=(67, 48, 34, 255))
    d.line((386, 412, 411, 900), fill=(239, 197, 126, 200), width=5)

    # The bridge crosses the strings. The two feet are marked separately.
    bridge = _path((340, 535), [
        ((392, 500), (452, 486), (512, 486)),
        ((572, 486), (632, 500), (684, 535)),
        ((674, 586), (642, 608), (620, 610)),
        ((562, 597), (462, 597), (404, 610)),
        ((382, 608), (350, 586), (340, 535)),
    ])
    d.polygon(bridge, fill=(157, 103, 59, 255), outline=(58, 40, 28, 255))
    d.line((402, 574, 422, 628), fill=(236, 190, 120, 255), width=14)
    d.line((602, 574, 622, 628), fill=(236, 190, 120, 255), width=14)
    d.ellipse((393, 565, 433, 605), fill=(226, 190, 122, 235), outline=(58, 40, 28, 255), width=4)
    d.ellipse((592, 565, 632, 605), fill=(226, 190, 122, 235), outline=(58, 40, 28, 255), width=4)

    # In plan view the fitted soundpost appears as a small round end beneath
    # the treble/E-side bridge foot, slightly towards the tailpiece.
    d.ellipse((594, 660, 660, 726), fill=(188, 142, 82, 255),
              outline=(65, 48, 33, 255), width=6)
    d.ellipse((606, 672, 648, 714), outline=(245, 213, 154, 245), width=4)
    d.ellipse((621, 687, 633, 699), fill=(61, 46, 33, 255))

    d.text((66, 760), "BASS BAR", font=label_font, fill=(*GOLD_LIGHT, 255))
    d.line((224, 787, 375, 810), fill=(*GOLD_LIGHT, 245), width=4)
    d.text((732, 760), "SOUNDPOST", font=label_font, fill=(*IVORY, 255))
    d.line((742, 804, 652, 705), fill=(*IVORY, 235), width=4)
    d.text((88, 1004), "LONGITUDINAL MEMBER", font=small_font, fill=(*GOLD_LIGHT, 230))
    d.text((690, 1004), "FITTED BETWEEN PLATES", font=small_font, fill=(*TEAL_LIGHT, 245))

    # Bridge-line section: show the bass bar attached to the top plate and the
    # soundpost spanning the cavity to the back plate. This view is schematic.
    d.text((84, 1170), "CROSS-SECTION AT THE BRIDGE", font=note_font, fill=(*TEAL_LIGHT, 255))
    top_curve = _curve((150, 1360), (335, 1274), (689, 1274), (874, 1360), 42)
    back_curve = _curve((150, 1588), (335, 1675), (689, 1675), (874, 1588), 42)
    cavity = top_curve + list(reversed(back_curve))
    d.polygon(cavity, fill=(12, 33, 45, 215))
    d.line(top_curve, fill=(*GOLD_LIGHT, 255), width=18, joint="curve")
    d.line(back_curve, fill=(*TEAL_LIGHT, 250), width=18, joint="curve")
    d.line((150, 1360, 150, 1588), fill=(177, 133, 88, 245), width=18)
    d.line((874, 1360, 874, 1588), fill=(177, 133, 88, 245), width=18)

    # The bridge stands above the top plate with one foot on each side.
    bridge_section = [(382, 1315), (405, 1218), (445, 1188),
                      (579, 1188), (619, 1218), (642, 1315)]
    d.polygon(bridge_section, fill=(157, 103, 59, 255), outline=(58, 40, 28, 255))
    d.line((390, 1312, 426, 1318), fill=(66, 48, 35, 255), width=11)
    d.line((596, 1318, 634, 1312), fill=(66, 48, 35, 255), width=11)

    # Bass bar is bonded to the inside of the top plate under the bass/G foot.
    d.polygon([(354, 1355), (417, 1350), (432, 1402), (372, 1407)],
              fill=(176, 116, 64, 255), outline=(67, 48, 34, 255))
    # Soundpost spans from the inside of the top plate to the inside of the back plate.
    d.polygon([(625, 1350), (654, 1352), (675, 1552), (645, 1555)],
              fill=(188, 142, 82, 255), outline=(65, 48, 33, 255))
    d.line((638, 1370, 656, 1535), fill=(245, 213, 154, 230), width=4)

    d.text((70, 1420), "BASS BAR", font=small_font, fill=(*GOLD_LIGHT, 255))
    d.line((215, 1442, 375, 1392), fill=(*GOLD_LIGHT, 245), width=4)
    d.text((700, 1440), "SOUNDPOST", font=small_font, fill=(*IVORY, 255))
    d.line((700, 1464, 660, 1464), fill=(*IVORY, 235), width=4)
    d.text((96, 1610), "TOP PLATE", font=small_font, fill=(*GOLD_LIGHT, 255))
    d.line((250, 1624, 300, 1344), fill=(*GOLD_LIGHT, 210), width=3)
    d.text((720, 1610), "BACK PLATE", font=small_font, fill=(*TEAL_LIGHT, 255))
    d.line((720, 1624, 684, 1604), fill=(*TEAL_LIGHT, 220), width=3)
    d.text((610, 1712), "SCHEMATIC - NOT TO SCALE", font=small_font, fill=(*TEAL_LIGHT, 235))
    return image


def _waveform(transparent: bool = False):
    image = _background(transparent=transparent)
    _draw_violin(image, center=(495,1150), scale=.70, angle=18)
    d = ImageDraw.Draw(image, "RGBA")
    for row in range(6):
        pts = []
        for step in range(130):
            x = 440 + step * 4
            y = 450 + row * 70 + 26 * math.sin(step*.105+row*.32) * math.exp(-step/190)
            pts.append((round(x),round(y)))
        d.line(pts, fill=(221,179,103,165-row*16), width=4, joint="curve")
    for r in (65,110,165,220):
        d.arc((512-r,430-r,512+r,430+r),205,335,fill=(104,172,166,120),width=3)
    return image


def _melody_map(transparent: bool = False):
    image = _background(transparent=transparent)
    d = ImageDraw.Draw(image, "RGBA")
    for y in (570,640,710,780,850):
        d.line((90,y,930,y), fill=(*GOLD_LIGHT,80), width=3)
    notes = [(180,780),(300,710),(420,640),(540,680),(660,780),(780,850),(900,710)]
    for x,y in notes:
        d.ellipse((x-18,y-12,x+18,y+12), fill=(*IVORY,255),
                  outline=(*GOLD_LIGHT,255), width=3)
    curve = _curve((155,930),(350,470),(670,1030),(895,580),100)
    d.line(curve, fill=(*TEAL_LIGHT,230), width=8, joint="curve")
    _draw_violin(image, center=(512,1330), scale=.48, angle=-3)
    return image


def _comparison(transparent: bool = False):
    image = _background(transparent=transparent)
    d = ImageDraw.Draw(image, "RGBA")
    d.line((512,280,512,1470), fill=(*GOLD_LIGHT,90), width=3)
    d.ellipse((100,330,480,710), outline=(*TEAL_LIGHT,125), width=5)
    d.ellipse((544,330,924,710), outline=(*GOLD_LIGHT,125), width=5)
    for side, color in ((-1,TEAL_LIGHT),(1,GOLD_LIGHT)):
        origin = 512 + side * 215
        for row in range(5):
            pts = []
            for step in range(80):
                x = origin - 135 + step * 3.4
                y = 840 + row*52 + 27*math.sin(step*(.07+row*.004))*(1 if side < 0 else .6)
                pts.append((round(x),round(y)))
            d.line(pts, fill=(*color,180-row*20), width=4)
    _draw_violin(image, center=(512,1360), scale=.43)
    return image


def _cover(transparent: bool = False):
    image = _background(transparent=transparent)
    _draw_violin(image, center=(480,1180), scale=.89, angle=-18)
    d = ImageDraw.Draw(image, "RGBA")
    bow = _curve((145,480),(340,520),(680,1020),(890,1190),80)
    d.line(bow, fill=(33,29,27,180), width=20, joint="curve")
    d.line(bow, fill=(*GOLD_LIGHT,215), width=4, joint="curve")
    for r in (150,235,320):
        d.arc((512-r,390-r*.45,512+r,390+r*.45),195,345,
              fill=(*TEAL_LIGHT,130), width=4)
    return image


def _scene_profile(plan: dict[str, Any] | None) -> str:
    """Choose a closed local illustration family from safe topic keywords only."""
    if not isinstance(plan, dict):
        return "violin"
    text = " ".join(
        str(plan.get(key) or "")
        for key in ("topic", "title", "core_claim", "narration_script")
    ).casefold()
    studio_terms = (
        "roomtune", "room correction", "room acoustics", "acoustic treatment",
        "studio monitor", "monitor response", "monitor playback",
        "audio interface", "onboard dsp", "monitor correction",
    )
    return "studio_acoustics" if any(term in text for term in studio_terms) else "violin"


def _draw_studio_monitor(draw: ImageDraw.ImageDraw, x: int, y: int, scale: float = 1.0):
    """Draw a compact nearfield monitor with controlled, recognisable geometry."""
    w, h = round(190 * scale), round(320 * scale)
    draw.rounded_rectangle((x, y, x + w, y + h), radius=round(16 * scale),
                           fill=(27, 39, 47, 255), outline=(*GOLD_LIGHT, 255),
                           width=max(2, round(4 * scale)))
    draw.rounded_rectangle((x + round(12*scale), y + round(12*scale),
                            x + w - round(12*scale), y + h - round(12*scale)),
                           radius=round(10*scale), outline=(105, 140, 142, 180),
                           width=max(1, round(2*scale)))
    cx = x + w // 2
    cy = y + round(132 * scale)
    radius = round(64 * scale)
    draw.ellipse((cx-radius, cy-radius, cx+radius, cy+radius),
                 fill=(11, 20, 29, 255), outline=(*TEAL_LIGHT, 255),
                 width=max(2, round(4*scale)))
    draw.ellipse((cx-round(42*scale), cy-round(42*scale),
                  cx+round(42*scale), cy+round(42*scale)),
                 fill=(46, 68, 74, 255), outline=(*GOLD, 255),
                 width=max(2, round(3*scale)))
    draw.ellipse((cx-round(15*scale), cy-round(15*scale),
                  cx+round(15*scale), cy+round(15*scale)),
                 fill=(*GOLD_LIGHT, 255))
    tweeter_y = y + round(238 * scale)
    tweeter_r = round(27 * scale)
    draw.ellipse((cx-tweeter_r, tweeter_y-tweeter_r,
                  cx+tweeter_r, tweeter_y+tweeter_r),
                 fill=(11, 20, 29, 255), outline=(*TEAL_LIGHT, 255),
                 width=max(2, round(3*scale)))
    draw.ellipse((cx-round(8*scale), tweeter_y-round(8*scale),
                  cx+round(8*scale), tweeter_y+round(8*scale)),
                 fill=(*GOLD_LIGHT, 255))
    led = y + h - round(28*scale)
    draw.ellipse((cx-round(4*scale), led-round(4*scale),
                  cx+round(4*scale), led+round(4*scale)),
                 fill=(*TEAL_LIGHT, 255))


def _draw_measurement_mic(draw: ImageDraw.ImageDraw, x: int, y: int, scale: float = 1.0):
    """Draw a calibration microphone and stand without labels or fabricated readings."""
    stem_top = y - round(115 * scale)
    capsule_w, capsule_h = round(23*scale), round(62*scale)
    draw.rounded_rectangle((x-capsule_w//2, stem_top, x+capsule_w//2,
                            stem_top+capsule_h), radius=round(10*scale),
                           fill=(224, 216, 194, 255), outline=(*GOLD, 255),
                           width=max(2, round(3*scale)))
    draw.line((x, stem_top+capsule_h, x, y+round(150*scale)),
              fill=(219, 209, 181, 255), width=max(2, round(5*scale)))
    draw.line((x, y+round(90*scale), x-round(60*scale), y+round(155*scale)),
              fill=(*GOLD_LIGHT, 255), width=max(2, round(4*scale)))
    draw.line((x, y+round(90*scale), x+round(60*scale), y+round(155*scale)),
              fill=(*GOLD_LIGHT, 255), width=max(2, round(4*scale)))
    draw.line((x, y+round(145*scale), x, y+round(190*scale)),
              fill=(*GOLD_LIGHT, 255), width=max(2, round(4*scale)))


def _studio_macro(transparent: bool = False):
    """A listening-room overview: nearfield monitors, calibration mic and violin context."""
    image = _background(transparent=transparent)
    d = ImageDraw.Draw(image, "RGBA")
    # Acoustic wall panels and perspective floor.
    for x in (115, 335, 555, 775):
        d.rounded_rectangle((x, 250, x+125, 490), radius=10,
                            fill=(22, 46, 55, 170), outline=(106, 158, 155, 115), width=3)
        for offset in (32, 76, 120, 164, 208):
            d.line((x+18, 250+offset, x+107, 250+offset),
                   fill=(118, 158, 151, 38), width=2)
    d.line((90, 1180, 934, 1180), fill=(*GOLD_LIGHT, 125), width=3)
    d.line((170, 1180, 512, 1515), fill=(*GOLD_LIGHT, 54), width=3)
    d.line((854, 1180, 512, 1515), fill=(*GOLD_LIGHT, 54), width=3)

    _draw_studio_monitor(d, 115, 615, .88)
    _draw_studio_monitor(d, 742, 615, .88)
    _draw_measurement_mic(d, 512, 925, .90)
    for radius in (95, 145, 205):
        d.arc((512-radius, 760-radius*.45, 512+radius, 760+radius*.45),
              195, 345, fill=(*GOLD_LIGHT, 115), width=3)
    # A restrained violin silhouette links the room-correction story to the channel.
    _draw_violin(image, center=(512, 1515), scale=.34, angle=0)
    return image


def _studio_measurement(transparent: bool = False):
    """A conceptual calibration path with a mic, two monitors and an illustrative response curve."""
    image = _background(transparent=transparent)
    d = ImageDraw.Draw(image, "RGBA")

    # Response plot; no ticks or numeric values because no real-room measurement is supplied.
    d.rounded_rectangle((100, 230, 924, 590), radius=22,
                        fill=(9, 22, 35, 165), outline=(*GOLD_LIGHT, 105), width=3)
    for y in (310, 390, 470, 550):
        d.line((140, y, 884, y), fill=(126, 158, 160, 50), width=2)
    before = []
    after = []
    for step in range(100):
        x = 150 + step * 7
        phase = step / 99
        y1 = 420 + 74*math.sin(phase*math.pi*4) + 24*math.sin(phase*math.pi*11)
        y2 = 420 + 18*math.sin(phase*math.pi*4 + .25)
        before.append((round(x), round(y1)))
        after.append((round(x), round(y2)))
    d.line(before, fill=(*TEAL_LIGHT, 210), width=5, joint="curve")
    d.line(after, fill=(*GOLD_LIGHT, 240), width=5, joint="curve")

    _draw_studio_monitor(d, 95, 790, .68)
    _draw_studio_monitor(d, 739, 790, .68)
    _draw_measurement_mic(d, 512, 980, .95)

    # Audio interface panel, controls and signal path.
    d.rounded_rectangle((252, 1300, 772, 1570), radius=24,
                        fill=(23, 35, 43, 255), outline=(*GOLD_LIGHT, 230), width=5)
    d.rounded_rectangle((280, 1330, 744, 1535), radius=14,
                        outline=(112, 158, 154, 150), width=3)
    for index, x in enumerate((350, 458, 566, 674)):
        d.ellipse((x-33, 1370-33, x+33, 1370+33),
                  fill=(10, 19, 27, 255), outline=(*GOLD_LIGHT, 240), width=4)
        d.arc((x-24, 1370-24, x+24, 1370+24), 205, 330,
              fill=(*TEAL_LIGHT, 255), width=4)
        d.line((x, 1370, x+round(19*math.cos(index*.55)),
                1370-round(19*math.sin(index*.55))),
               fill=(242, 229, 199, 255), width=4)
        d.rounded_rectangle((x-30, 1450, x+30, 1500), radius=8,
                            fill=(45, 66, 70, 255), outline=(129, 166, 157, 170), width=2)
    return image


def _studio_cover(transparent: bool = False):
    """A violin performance payoff placed inside the same treated listening room."""
    image = _background(transparent=transparent)
    d = ImageDraw.Draw(image, "RGBA")
    _draw_studio_monitor(d, 80, 760, .58)
    _draw_studio_monitor(d, 770, 760, .58)
    for radius in (145, 220, 295):
        d.arc((512-radius, 420-radius*.36, 512+radius, 420+radius*.36),
              195, 345, fill=(*TEAL_LIGHT, 110), width=4)
    _draw_violin(image, center=(490, 1215), scale=.92, angle=-16)
    d = ImageDraw.Draw(image, "RGBA")
    bow = _curve((145, 510), (350, 560), (670, 1050), (900, 1210), 80)
    d.line(bow, fill=(33, 29, 27, 190), width=20, joint="curve")
    d.line(bow, fill=(*GOLD_LIGHT, 220), width=4, joint="curve")
    return image



def _vibrato_fingerboard(transparent: bool = False):
    """Show a violin stopping finger rocking lengthwise along one string."""
    image = _background(transparent=transparent)
    d = ImageDraw.Draw(image, "RGBA")
    title_font = ImageFont.load_default(size=40)
    label_font = ImageFont.load_default(size=27)
    small_font = ImageFont.load_default(size=22)

    d.text((78, 76), "VIOLIN FINGERBOARD", font=title_font, fill=(*IVORY, 255))
    d.text((82, 136), "VIBRATO ROCKS THE STOPPING FINGER", font=small_font, fill=(*TEAL_LIGHT, 255))

    # A cropped neck and fingerboard. Strings run lengthwise from the scroll
    # toward the bridge; the contact point moves along that same axis.
    neck = [(365, 275), (659, 275), (625, 1545), (399, 1545)]
    d.polygon(neck, fill=(67, 47, 38, 255), outline=(*GOLD_LIGHT, 255), width=8)
    board = [(405, 300), (619, 300), (590, 1500), (434, 1500)]
    d.polygon(board, fill=(28, 28, 27, 255), outline=(118, 91, 63, 255), width=5)

    # Four strings are shown; the stopped string is highlighted.
    string_x = (455, 493, 531, 569)
    for index, x in enumerate(string_x):
        color = GOLD_LIGHT if index == 1 else (226, 211, 178, 210)
        width = 5 if index == 1 else 3
        d.line((x, 322, x - 1, 1475), fill=(*color, 245), width=width)
    d.line((405, 338, 619, 338), fill=(*GOLD, 255), width=8)
    d.line((435, 1462, 590, 1462), fill=(*GOLD, 255), width=8)

    # Two translucent outlines show the small lengthwise rocking range.
    d.rounded_rectangle(
        (442, 735, 546, 905), radius=48,
        outline=(*TEAL_LIGHT, 160), width=8,
    )
    d.rounded_rectangle(
        (442, 895, 546, 1065), radius=48,
        outline=(*GOLD_LIGHT, 160), width=8,
    )

    # The central fingertip presses the highlighted string. The stylised hand
    # is deliberately cropped so the teaching focus remains on contact position.
    hand = [(295, 805), (354, 748), (425, 752), (463, 796),
            (512, 803), (538, 840), (529, 888), (485, 914),
            (426, 902), (377, 944), (324, 927), (286, 878)]
    d.polygon(hand, fill=(151, 100, 74, 245), outline=(*GOLD_LIGHT, 240), width=5)
    d.rounded_rectangle(
        (424, 785, 539, 925), radius=48,
        fill=(190, 143, 111, 255), outline=(239, 205, 164, 255), width=5,
    )
    d.ellipse((473, 826, 525, 881), fill=(225, 185, 149, 255),
              outline=(247, 220, 183, 255), width=4)
    d.line((500, 845, 500, 880), fill=(*GOLD_LIGHT, 255), width=5)

    # Direction arrows follow the string axis: toward scroll and toward bridge.
    d.line((708, 835, 708, 665), fill=(*TEAL_LIGHT, 255), width=8)
    d.polygon([(708, 625), (681, 675), (735, 675)], fill=(*TEAL_LIGHT, 255))
    d.line((708, 962, 708, 1135), fill=(*GOLD_LIGHT, 255), width=8)
    d.polygon([(708, 1175), (681, 1125), (735, 1125)], fill=(*GOLD_LIGHT, 255))
    d.text((752, 645), "TOWARD", font=small_font, fill=(*TEAL_LIGHT, 255))
    d.text((752, 675), "SCROLL", font=label_font, fill=(*TEAL_LIGHT, 255))
    d.text((752, 1095), "TOWARD", font=small_font, fill=(*GOLD_LIGHT, 255))
    d.text((752, 1125), "BRIDGE", font=label_font, fill=(*GOLD_LIGHT, 255))
    d.text((82, 1630), "THE FINGER MOVES ALONG THE STRING", font=label_font, fill=(*IVORY, 255))
    return image


def _vibrato_spectrum(transparent: bool = False):
    """Compare two vibrato phases through pitch shift and changing harmonic balance."""
    image = _background(transparent=transparent)
    d = ImageDraw.Draw(image, "RGBA")
    title_font = ImageFont.load_default(size=40)
    label_font = ImageFont.load_default(size=28)
    small_font = ImageFont.load_default(size=22)

    d.text((78, 76), "VIBRATO CHANGES THE SPECTRUM", font=title_font, fill=(*IVORY, 255))
    d.text((82, 136), "PITCH MOVES; HARMONIC STRENGTHS ALSO VARY", font=small_font,
           fill=(*TEAL_LIGHT, 255))

    left, right, top, bottom = 128, 906, 365, 1395
    d.line((left, bottom, right, bottom), fill=(*IVORY, 220), width=5)
    d.line((left, bottom, left, top), fill=(*IVORY, 220), width=5)
    d.text((left, bottom + 32), "LOWER FREQUENCY", font=small_font, fill=(*TEAL_LIGHT, 255))
    d.text((right - 225, bottom + 32), "HIGHER FREQUENCY", font=small_font,
           fill=(*TEAL_LIGHT, 255))

    # Harmonic peaks shift slightly in frequency and change relative height
    # between two points in the vibrato cycle. The curves are schematic, not data.
    base_x = [205, 325, 445, 565, 685, 805]
    lower_heights = [355, 520, 430, 315, 390, 250]
    higher_heights = [405, 390, 555, 265, 315, 360]
    for x, height in zip(base_x, lower_heights):
        d.line((x - 8, bottom, x - 8, bottom - height), fill=(*TEAL_LIGHT, 220), width=13)
        d.ellipse((x - 17, bottom - height - 10, x + 1, bottom - height + 10),
                  fill=(*TEAL_LIGHT, 245))
    for x, height in zip(base_x, higher_heights):
        d.line((x + 8, bottom, x + 8, bottom - height), fill=(*GOLD_LIGHT, 210), width=11)
        d.ellipse((x - 1, bottom - height - 9, x + 17, bottom - height + 9),
                  fill=(*GOLD_LIGHT, 245))

    lower_curve = [
        (base_x[0] - 8, bottom - lower_heights[0]),
        (base_x[1] - 8, bottom - lower_heights[1]),
        (base_x[2] - 8, bottom - lower_heights[2]),
        (base_x[3] - 8, bottom - lower_heights[3]),
        (base_x[4] - 8, bottom - lower_heights[4]),
        (base_x[5] - 8, bottom - lower_heights[5]),
    ]
    higher_curve = [
        (base_x[0] + 8, bottom - higher_heights[0]),
        (base_x[1] + 8, bottom - higher_heights[1]),
        (base_x[2] + 8, bottom - higher_heights[2]),
        (base_x[3] + 8, bottom - higher_heights[3]),
        (base_x[4] + 8, bottom - higher_heights[4]),
        (base_x[5] + 8, bottom - higher_heights[5]),
    ]
    d.line(lower_curve, fill=(*TEAL_LIGHT, 210), width=5, joint="curve")
    d.line(higher_curve, fill=(*GOLD_LIGHT, 210), width=5, joint="curve")
    d.text((132, 255), "LOWER PITCH PHASE", font=label_font, fill=(*TEAL_LIGHT, 255))
    d.text((595, 255), "HIGHER PITCH PHASE", font=label_font, fill=(*GOLD_LIGHT, 255))
    d.text((130, 1530), "SCHEMATIC HARMONIC COMPARISON - NOT MEASURED DATA",
           font=small_font, fill=(*IVORY, 225))
    return image


def _quantization_steps(transparent: bool = False):
    """Show coarse and fine sample-level steps following the same smooth signal."""
    image = _background(transparent=transparent)
    d = ImageDraw.Draw(image, "RGBA")
    title_font = ImageFont.load_default(size=40)
    label_font = ImageFont.load_default(size=28)
    small_font = ImageFont.load_default(size=22)

    d.text((78, 76), "DIGITAL AUDIO USES DISCRETE LEVELS", font=title_font,
           fill=(*IVORY, 255))
    d.text((82, 136), "MORE AVAILABLE LEVELS FOLLOW THE SIGNAL MORE CLOSELY",
           font=small_font, fill=(*TEAL_LIGHT, 255))

    def smooth_y(x: float, center: float, amplitude: float, phase: float = 0.0) -> float:
        return center - amplitude * math.sin((x - 155) / 650 * math.tau + phase)

    # Two panels are drawn as open compositions, not boxed cards.
    rows = [
        (560, 320, 7, GOLD_LIGHT, "COARSER LEVEL STEPS"),
        (1190, 320, 24, TEAL_LIGHT, "FINER LEVEL STEPS"),
    ]
    for center, amplitude, levels, color, label in rows:
        d.text((126, center - 250), label, font=label_font, fill=(*color, 255))
        d.line((128, center + 120, 896, center + 120), fill=(*IVORY, 190), width=3)
        points = []
        for x in range(145, 881, 5):
            y = smooth_y(x, center, amplitude)
            level = round((center - y) / (amplitude * 2) * (levels - 1))
            quantized_y = center - (level / max(1, levels - 1) * (amplitude * 2) - amplitude)
            points.append((x, round(quantized_y)))
        step_points = []
        for index, (x, y) in enumerate(points):
            if index == 0:
                step_points.append((x, y))
            else:
                prev_x, prev_y = points[index - 1]
                step_points.extend([(x, prev_y), (x, y)])
        d.line(step_points, fill=(*color, 235), width=7, joint="curve")
        smooth = [(x, round(smooth_y(x, center, amplitude))) for x in range(145, 881, 5)]
        d.line(smooth, fill=(*IVORY, 125), width=3)
    d.text((130, 1580), "SAME SIGNAL, DIFFERENT LEVEL RESOLUTION", font=small_font,
           fill=(*IVORY, 235))
    return image



def _melody_triad(transparent: bool = False):
    """Show three distinct chord tones forming one original melodic motive."""
    image = _background(transparent=transparent)
    d = ImageDraw.Draw(image, "RGBA")
    title_font = ImageFont.load_default(size=40)
    small_font = ImageFont.load_default(size=23)
    d.text((78, 76), "THREE CHORD TONES", font=title_font, fill=(*IVORY, 255))
    d.text((82, 136), "ONE MINOR-TRIAD MOTIVE", font=small_font, fill=(*TEAL_LIGHT, 255))

    points = [(238, 1110), (512, 660), (786, 1110)]
    d.line(points, fill=(*GOLD_LIGHT, 230), width=9, joint="curve")
    d.line([(238, 1180), (786, 1180)], fill=(*TEAL_LIGHT, 90), width=3)
    for index, (x, y) in enumerate(points):
        radius = 46 if index == 1 else 38
        d.ellipse((x - radius * 1.9, y - radius * 1.9,
                   x + radius * 1.9, y + radius * 1.9),
                  fill=(*GOLD, 35))
        d.ellipse((x - radius, y - radius, x + radius, y + radius),
                  fill=(*GOLD_LIGHT, 255), outline=(*IVORY, 255), width=5)
        d.ellipse((x - 10, y - 10, x + 10, y + 10), fill=(*NAVY, 255))
    d.text((140, 1325), "ROOT", font=small_font, fill=(*IVORY, 245))
    d.text((462, 455), "THIRD", font=small_font, fill=(*IVORY, 245))
    d.text((707, 1325), "FIFTH", font=small_font, fill=(*IVORY, 245))
    d.text((150, 1555), "A SMALL SET OF NOTES CAN SHAPE A MOTIVE",
           font=small_font, fill=(*TEAL_LIGHT, 245))
    return image


def _melody_neighbor(transparent: bool = False):
    """Show a neighboring ornamental pitch resolving back to a triad tone."""
    image = _background(transparent=transparent)
    d = ImageDraw.Draw(image, "RGBA")
    title_font = ImageFont.load_default(size=39)
    small_font = ImageFont.load_default(size=23)
    d.text((78, 76), "ONE NEIGHBORING NOTE", font=title_font, fill=(*IVORY, 255))
    d.text((82, 136), "BRIEFLY DECORATES THE TRIAD", font=small_font,
           fill=(*TEAL_LIGHT, 255))

    chord = [(210, 1150), (460, 790), (710, 1150)]
    d.line(chord, fill=(*GOLD_LIGHT, 220), width=8, joint="curve")
    neighbor = (832, 780)
    d.line([chord[2], (782, 920), neighbor], fill=(*TEAL_LIGHT, 205), width=6)
    d.line([neighbor, (892, 952), chord[2]], fill=(*TEAL_LIGHT, 205), width=6)
    for x, y in chord:
        d.ellipse((x - 62, y - 62, x + 62, y + 62),
                  fill=(*GOLD, 42), outline=(*GOLD_LIGHT, 255), width=7)
        d.ellipse((x - 12, y - 12, x + 12, y + 12), fill=(*NAVY, 255))
    x, y = neighbor
    d.ellipse((x - 44, y - 44, x + 44, y + 44),
              fill=(*TEAL, 45), outline=(*TEAL_LIGHT, 255), width=7)
    d.ellipse((x - 10, y - 10, x + 10, y + 10), fill=(*NAVY, 255))
    d.text((112, 1375), "TRIAD TONES", font=small_font, fill=(*GOLD_LIGHT, 255))
    d.text((680, 615), "NEIGHBOR", font=small_font, fill=(*TEAL_LIGHT, 255))
    d.text((118, 1585), "THE LINE RETURNS TO ITS HARMONIC FOUNDATION",
           font=small_font, fill=(*IVORY, 245))
    return image


def render_scene(scene: dict[str, Any], index: int, plan: dict[str, Any] | None,
                 output_path: str | Path, *, transparent_background: bool = False) -> Path:
    """Render a reviewed visual mode from a closed set of deterministic local compositions."""
    del index  # Scene prompts are descriptive metadata, never executable input.
    if not isinstance(scene, dict):
        raise ValueError("Scene must be a JSON object.")
    mode = str(scene.get("visual_mode") or "").strip().casefold()
    profile = _scene_profile(plan)
    renderers = {
        "macro_illustration": _studio_macro if profile == "studio_acoustics" else _macro,
        "vibrato_fingerboard": _vibrato_fingerboard,
        "vibrato_spectrum": _vibrato_spectrum,
        "quantization_steps": _quantization_steps,
        "melody_triad": _melody_triad,
        "melody_neighbor": _melody_neighbor,
        "mechanism_illustration": _mechanism,
        "internal_anatomy_illustration": _internal_anatomy,
        "violin_internal_cutaway": _violin_internal_cutaway,
        "waveform": _studio_measurement if profile == "studio_acoustics" else _waveform,
        "melody_map": _melody_map,
        "comparison": _comparison,
        "cover_performance": _studio_cover if profile == "studio_acoustics" else _cover,
    }
    renderer = renderers.get(mode)
    if not isinstance(transparent_background, bool):
        raise ValueError("transparent_background must be a boolean.")
    if renderer is None:
        raise ValueError(f"Unsupported local vector illustration mode: {mode or '[missing]'}")
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    image = renderer(transparent=transparent_background)
    if image.size != (WIDTH, HEIGHT):
        raise ValueError(f"Unexpected illustration size: {image.size}")
    suffix = target.suffix.casefold()
    if transparent_background and suffix in {".jpg", ".jpeg"}:
        raise ValueError("Transparent local vector plates must be saved as PNG.")
    if suffix in {".jpg", ".jpeg"}:
        image.convert("RGB").save(target, format="JPEG", quality=93, optimize=True, progressive=True)
    elif suffix == ".png":
        image.save(target, format="PNG", optimize=True)
    else:
        raise ValueError(f"Unsupported illustration file extension: {suffix or '[missing]'}")
    return target
