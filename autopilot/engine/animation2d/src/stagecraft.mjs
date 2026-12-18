const ENVIRONMENTS = new Set(["city_night", "forest_dusk", "space", "concert_stage", "laboratory", "abstract"]);
const KINDS = new Set(["orb", "spark", "leaf", "light_streak", "music_note", "gear", "ring", "comet", "particle", "violin", "image_asset", "microscope", "book", "lightbulb", "smartphone", "laptop", "camera", "atom", "dna", "plant", "clock", "house", "car", "magnifying_glass", "scientist", "educator", "musician"]);
const MOTIONS = new Set(["float", "drift", "orbit", "rotate", "pulse", "flicker", "sway", "travel_left", "travel_right", "bob"]);

const escape = value => String(value ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;")
  .replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&apos;");
function safeId(value) {
  const id = String(value || "").toLowerCase().replace(/[^a-z0-9_-]+/g, "-").replace(/^-+|-+$/g, "");
  if (!id) throw new TypeError("Stagecraft IDs must contain at least one safe character.");
  if (id.length <= 48) return id;
  // Preserve a readable prefix and append a stable FNV-1a fingerprint so long
  // generated scene/object names remain deterministic and collision-resistant.
  let hash = 2166136261;
  for (let index = 0; index < id.length; index += 1) {
    hash = Math.imul(hash ^ id.charCodeAt(index), 16777619);
  }
  const suffix = (hash >>> 0).toString(16).padStart(8, "0");
  const prefix = id.slice(0, 39).replace(/[-_]+$/g, "") || "node";
  return prefix + "-" + suffix;
}
function bounded(value, fallback, low, high) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? Math.min(high, Math.max(low, parsed)) : fallback;
}
function color(value, fallback) {
  if (value == null || value === "") return fallback;
  if (!/^#[0-9a-fA-F]{6}$/.test(String(value))) throw new TypeError("Stagecraft colours must be six-digit hexadecimal values.");
  return String(value);
}
function safeImageAssetPath(value) {
  const source = String(value || "").trim();
  const parts = source.split("/");
  const safeFilename = parts.length === 4 && /^[a-z0-9]+(?:-[a-z0-9]+)*[.]png$/.test(parts[3]);
  const mintPath = safeFilename && parts[0] === "assets" && parts[1] === "visual-instruments" && parts[2] === "mint-cc0";
  const vectorPlatePath = safeFilename && parts[0] === "assets" && parts[1] === "visual-plates" && parts[2] === "local-vector";
  if (!mintPath && !vectorPlatePath) {
    throw new TypeError("Stagecraft image assets must use a catalogued local PNG path.");
  }
  return source;
}
function createNode(sceneId, id, x, y, content, motion, amplitude, period, depthPlane = "midground") {
  return {
    id: sceneId + "-stagecraft-" + safeId(id),
    x, y, content, motion, amplitude, period, depthPlane
  };
}
function nodeMarkup(item) {
  const depth = item.depthPlane || "midground";
  return '<g transform="translate(' + item.x.toFixed(1) + ' ' + item.y.toFixed(1) + ')"><g class="stagecraft-node stagecraft-node--' + depth +
    '" data-depth-plane="' + depth + '" id="' + escape(item.id) + '">' + item.content + '</g></g>';
}
function environmentFor(scene, width, height) {
  const theme = String(scene.stagecraft.environment || "").toLowerCase();
  if (!ENVIRONMENTS.has(theme)) throw new TypeError("Unsupported stagecraft environment: " + theme);
  const sceneId = safeId(scene.id);
  const nodes = [];
  const add = (id, x, y, content, motion, amplitude = 22, period = 3.5) =>
    nodes.push(createNode(
      sceneId, id, x * width, y * height, content, motion, amplitude, period,
      String(id).includes("depth-foreground-") ? "foreground" : "midground"
    ));
  let top, bottom, accent, base = "";

  if (theme === "city_night") {
    top = "#071328"; bottom = "#173b52"; accent = "#5ed6db";
    base += '<circle cx="' + width * .78 + '" cy="' + height * .18 + '" r="' + width * .07 + '" fill="#dce8ee"/>';
    for (let i = 0; i < 15; i += 1) {
      const bw = width * (.035 + (i % 4) * .009), bh = height * (.14 + (i * 13 % 21) / 100);
      const x = i * width / 15, y = height - bh;
      base += '<rect x="' + x + '" y="' + y + '" width="' + bw + '" height="' + bh + '" fill="' +
        (i % 2 ? "#10283d" : "#0b2031") + '"/>';
      for (let row = 0; row < 4; row += 1) {
        base += '<rect x="' + (x + bw * .22) + '" y="' + (y + 16 + row * 24) +
          '" width="' + Math.max(2, bw * .16) + '" height="7" rx="2" fill="#e8c991" opacity="' +
          ((i + row) % 3 ? ".5" : ".12") + '"/>';
      }
    }
    base += '<path d="M0 ' + height * .89 + ' Q' + width * .5 + ' ' + height * .82 + ' ' + width +
      ' ' + height * .9 + ' V' + height + ' H0Z" fill="#07111c"/>';
    add("city-haze", .28, .69, '<ellipse rx="' + width * .22 + '" ry="' + height * .035 +
      '" fill="#54c7cc" opacity=".35" filter="url(#' + sceneId + '-blur)"/>', "drift", width * .07, 9);
    add("traffic-a", .05, .84, '<path d="M-90 0 H90" stroke="#d4fbf1" stroke-width="4" stroke-linecap="round"/>' +
      '<path d="M-90 0 H90" stroke="#55d8dc" stroke-width="11" opacity=".45" filter="url(#' + sceneId + '-blur)"/>',
      "travel_right", width * .55, 3.2);
    add("traffic-b", .95, .92, '<path d="M-75 0 H75" stroke="#fff0c8" stroke-width="4" stroke-linecap="round"/>' +
      '<path d="M-75 0 H75" stroke="#e8a36d" stroke-width="10" opacity=".4"/>', "travel_left", width * .6, 2.8);
    add("signal-glow", .52, .42, '<circle r="' + width * .09 + '" fill="#5ed6db" opacity=".18"/>' +
      '<circle r="' + width * .03 + '" fill="#b5ffff"/>', "pulse", 16, 4.1);
  } else if (theme === "forest_dusk") {
    top = "#1a3038"; bottom = "#596f5b"; accent = "#f0d28b";
    base += '<path d="M0 ' + height * .74 + ' Q' + width * .28 + ' ' + height * .61 + ' ' +
      width * .53 + ' ' + height * .76 + ' T' + width + ' ' + height * .7 + ' V' + height + ' H0Z" fill="#17352b"/>';
    for (let i = 0; i < 9; i += 1) {
      const x = i * width / 8, topY = height * (.1 + (i % 3) * .06);
      base += '<path d="M' + x + ' ' + height + ' Q' + (x + 22) + ' ' + height * .55 + ' ' +
        x + ' ' + topY + '" stroke="#091d1a" stroke-width="' + width * .026 + '" fill="none"/>' +
        '<ellipse cx="' + x + '" cy="' + topY + '" rx="' + width * .12 + '" ry="' + height * .14 +
        '" fill="' + (i % 2 ? "#214a3b" : "#2c5541") + '"/>';
    }
    for (let i = 0; i < 5; i += 1) {
      add("leaf-" + i, .12 + i * .18, .32 + (i % 2) * .15,
        '<path d="M0 0 Q22 -23 46 -2 Q20 18 0 0Z" fill="' + (i % 2 ? "#b6cd86" : "#79a56c") + '"/>',
        "sway", 15 + i * 2, 2.7 + i * .3);
    }
    for (let i = 0; i < 4; i += 1) {
      add("firefly-" + i, .15 + i * .21, .56 + (i % 2) * .12,
        '<circle r="5" fill="#fff1aa"/><circle r="20" fill="#f3d982" opacity=".25"/>',
        "flicker", 6, 1.3 + i * .35);
    }
  } else if (theme === "space") {
    top = "#050a20"; bottom = "#141e43"; accent = "#8b9dff";
    for (let i = 0; i < 55; i += 1) {
      const x = (i * 137.5) % width, y = (i * 91.7) % height;
      base += '<circle cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="' +
        (1.2 + i % 4 * .6) + '" fill="#eaf0ff" opacity="' + (.25 + i % 4 * .14) + '"/>';
    }
    base += '<circle cx="' + width * .73 + '" cy="' + height * .3 + '" r="' + width * .11 +
      '" fill="#b58bbd" opacity=".68"/><ellipse cx="' + width * .73 + '" cy="' + height * .3 +
      '" rx="' + width * .17 + '" ry="' + width * .05 + '" fill="none" stroke="#e6c8ed" stroke-width="6" opacity=".55"/>';
    add("orbit-moon", .27, .34, '<circle r="' + width * .025 + '" fill="#7cc9e0"/>' +
      '<circle r="' + width * .06 + '" fill="none" stroke="#9abfff" stroke-width="3" opacity=".65"/>', "orbit", width * .09, 9);
    add("comet-a", .08, .23, '<path d="M-105 0 Q-35 -12 0 0" fill="none" stroke="#a8c3ff" stroke-width="8" opacity=".5"/>' +
      '<circle r="6" fill="#fff"/>', "travel_right", width * .58, 5.2);
    add("comet-b", .92, .61, '<path d="M-80 0 Q-30 -10 0 0" fill="none" stroke="#d5a8ff" stroke-width="7" opacity=".5"/>' +
      '<circle r="5" fill="#fff"/>', "travel_left", width * .58, 7);
    add("stardust", .49, .75, '<path d="M0 -18 L5 -5 L18 0 L5 5 L0 18 L-5 5 L-18 0 L-5 -5Z" fill="#e0e4ff"/>', "pulse", 13, 2.2);
  } else if (theme === "concert_stage") {
    // Architectural hall with velvet wings, acoustic panels and a reflective deck.
    top = "#050711"; bottom = "#171421"; accent = "#dfbd83";
    base += '<rect width="100%" height="100%" fill="#070a13"/>' +
      '<ellipse cx="' + width*.5 + '" cy="' + height*.43 + '" rx="' + width*.53 + '" ry="' + height*.44 +
      '" fill="url(#' + sceneId + '-hall-glow)"/>';
    base += '<path d="M0 0 H' + width*.22 + ' C' + width*.3 + ' ' + height*.2 + ' ' + width*.2 + ' ' + height*.59 + ' ' + width*.13 + ' ' + height +
      ' H0Z M' + width + ' 0 H' + width*.78 + ' C' + width*.7 + ' ' + height*.2 + ' ' + width*.8 + ' ' + height*.59 + ' ' + width*.87 + ' ' + height +
      ' H' + width + 'Z" fill="url(#' + sceneId + '-velvet)"/>';
    for(let i=0;i<10;i+=1){
      const x=width*(.018+i*.018), curve=10+(i%3)*7, op=.07+(i%3)*.025, mirror=width-x;
      base += '<path d="M'+x.toFixed(1)+' 0 C'+(x+curve)+' '+height*.28+' '+(x-curve*.4)+' '+height*.7+' '+(x-width*.01)+' '+height+
        '" fill="none" stroke="#c08a78" stroke-opacity="'+op+'" stroke-width="2"/>' +
        '<path d="M'+mirror.toFixed(1)+' 0 C'+(mirror-curve)+' '+height*.28+' '+(mirror+curve*.4)+' '+height*.7+' '+(mirror+width*.01)+' '+height+
        '" fill="none" stroke="#c08a78" stroke-opacity="'+op+'" stroke-width="2"/>';
    }
    base += '<path d="M'+width*.15+' '+height*.81+' V'+height*.28+' Q'+width*.5+' '+height*.06+' '+width*.85+' '+height*.28+
      ' V'+height*.81+'Z" fill="#0b101d" stroke="#9d805f" stroke-opacity=".34" stroke-width="3"/>' +
      '<path d="M'+width*.205+' '+height*.77+' V'+height*.31+' Q'+width*.5+' '+height*.12+' '+width*.795+' '+height*.31+
      ' V'+height*.77+'" fill="none" stroke="#c6a06d" stroke-opacity=".32" stroke-width="2"/>';
    for(let i=0;i<17;i+=1){
      const x=width*(.235+i*.033);
      base += '<path d="M'+x.toFixed(1)+' '+height*.32+' V'+height*.76+'" stroke="'+(i%2?"#789295":"#b18d63")+'" stroke-opacity=".13" stroke-width="2"/>';
    }
    base += '<path d="M'+width*.035+' '+height*.085+' H'+width*.965+' M'+width*.055+' '+height*.12+' H'+width*.945+
      '" fill="none" stroke="#9b8c7e" stroke-opacity=".45" stroke-width="5"/>';
    for(let i=0;i<9;i+=1){
      const x=width*(.12+i*.095);
      base += '<circle cx="'+x.toFixed(1)+'" cy="'+height*.085+'" r="'+(4+i%3)+'" fill="'+(i%2?"#f5d9a8":"#b7e3e0")+
        '" opacity=".82" filter="url(#'+sceneId+'-soft-glow)"/>';
    }
    base += '<path d="M'+width*.285+' '+height*.11+' L'+width*.08+' '+height*.84+' Q'+width*.5+' '+height*.74+' '+width*.45+' '+height*.84+'Z" fill="url(#'+sceneId+'-beam-teal)"/>' +
      '<path d="M'+width*.715+' '+height*.11+' L'+width*.92+' '+height*.84+' Q'+width*.5+' '+height*.74+' '+width*.55+' '+height*.84+'Z" fill="url(#'+sceneId+'-beam-amber)"/>' +
      '<path d="M'+width*.5+' '+height*.11+' L'+width*.29+' '+height*.81+' Q'+width*.5+' '+height*.72+' '+width*.71+' '+height*.81+'Z" fill="url(#'+sceneId+'-beam-center)"/>' +
      '<ellipse cx="'+width*.5+'" cy="'+height*.79+'" rx="'+width*.34+'" ry="'+height*.075+'" fill="url(#'+sceneId+'-floor-wash)"/>' +
      '<path d="M0 '+height*.83+' Q'+width*.5+' '+height*.77+' '+width+' '+height*.83+' V'+height+' H0Z" fill="url(#'+sceneId+'-floor)"/>';
    base = '<g class="concert-stage-architecture">' + base + '</g>';
    add("spotlight-left",.285,.105,'<path d="M0 0 L-205 '+height*.73+' Q0 '+height*.65+' 205 '+height*.73+'Z" fill="url(#'+sceneId+'-beam-teal)" opacity=".7"/><circle r="11" fill="#e9ffff" opacity=".9" filter="url(#'+sceneId+'-soft-glow)"/>',"sway",1.8,7.2);
    add("spotlight-right",.715,.105,'<path d="M0 0 L-205 '+height*.73+' Q0 '+height*.65+' 205 '+height*.73+'Z" fill="url(#'+sceneId+'-beam-amber)" opacity=".7"/><circle r="11" fill="#fff0cf" opacity=".9" filter="url(#'+sceneId+'-soft-glow)"/>',"sway",2,7.8);
    add("center-wash",.5,.21,'<ellipse rx="'+width*.25+'" ry="'+height*.24+'" fill="url(#'+sceneId+'-hall-glow)" opacity=".5"/>',"float",3.5,8.5);
    add("haze-left",.17,.64,'<ellipse rx="'+width*.22+'" ry="'+height*.035+'" fill="#8bc9ca" opacity=".22" filter="url(#'+sceneId+'-haze)"/>',"drift",12,10.5);
    add("haze-right",.82,.67,'<ellipse rx="'+width*.2+'" ry="'+height*.03+'" fill="#d8b88d" opacity=".18" filter="url(#'+sceneId+'-haze)"/>',"drift",15,12);
    for(let i=0;i<7;i+=1){
      add("stage-dust-"+i,.12+i*.125,.38+(i%3)*.105,
        '<circle r="'+(2+i%3)+'" fill="#f5e4c6"/><circle r="13" fill="#eac990" opacity=".14" filter="url(#'+sceneId+'-soft-glow)"/>',
        "float",8+i*1.2,4.1+i*.36);
    }
    add("floor-reflection",.5,.855,'<ellipse rx="'+width*.22+'" ry="'+height*.012+'" fill="#d9bd91" opacity=".2" filter="url(#'+sceneId+'-soft-glow)"/>',"pulse",2.6,6.5);
    add("warm-practical",.12,.27,'<circle r="6" fill="#f0d3a5"/><circle r="24" fill="#e3ba7a" opacity=".2" filter="url(#'+sceneId+'-soft-glow)"/>',"flicker",2.2,6.2);
    add("cool-practical",.88,.3,'<circle r="6" fill="#d3f2ef"/><circle r="22" fill="#80c7c5" opacity=".18" filter="url(#'+sceneId+'-soft-glow)"/>',"flicker",2,6.6);
  } else if (theme === "laboratory") {
    top = "#071a29"; bottom = "#17404a"; accent = "#62d7d1";
    for (let x = 0; x <= width; x += 48) base += '<path d="M' + x + ' 0 V' + height + '" stroke="#9ad7d5" stroke-opacity=".12"/>';
    for (let y = 0; y <= height; y += 48) base += '<path d="M0 ' + y + ' H' + width + '" stroke="#9ad7d5" stroke-opacity=".12"/>';
    // Keep the laboratory as a full-frame grid and atmospheric field, not a display card.
    base += '<ellipse cx="' + width * .5 + '" cy="' + height * .44 +
      '" rx="' + width * .44 + '" ry="' + height * .30 +
      '" fill="#62d7d1" fill-opacity=".045"/>';
    add("molecule-core", .5, .44, '<circle r="24" fill="#f0d08d"/><circle r="52" fill="none" stroke="#65d4d0" stroke-width="4"/>', "pulse", 13, 2.8);
    add("molecule-orbit-a", .5, .44, '<ellipse rx="132" ry="54" fill="none" stroke="#74d2cc" stroke-width="3"/><circle cx="132" cy="0" r="13" fill="#baf3e6"/>', "rotate", 360, 5.2);
    add("molecule-orbit-b", .5, .44, '<ellipse rx="184" ry="78" fill="none" stroke="#dfc58c" stroke-width="3"/><circle cx="-184" cy="0" r="11" fill="#efd398"/>', "rotate", -360, 6.5);
    add("signal-pulse", .5, .77, '<path d="M-238 0 H-112 L-72 -38 L-32 34 L12 -18 L54 0 H238" fill="none" stroke="#62d7d1" stroke-width="5" stroke-linejoin="round"/>', "drift", width * .08, 3.8);
    add("data-beacon", .86, .18, '<circle r="11" fill="#b6f3df"/><circle r="34" fill="none" stroke="#b6f3df" stroke-width="3"/>', "flicker", 10, 1.7);
  } else {
    top = "#080c1e"; bottom = "#172943"; accent = "#68d0cf";
    base += '<circle cx="' + width * .5 + '" cy="' + height * .47 + '" r="' + width * .26 +
      '" fill="none" stroke="#65cbc7" stroke-opacity=".2" stroke-width="2"/>' +
      '<circle cx="' + width * .5 + '" cy="' + height * .47 + '" r="' + width * .36 +
      '" fill="none" stroke="#e5c58d" stroke-opacity=".18" stroke-width="2"/>';
    add("abstract-ring-a", .5, .47, '<ellipse rx="' + width * .24 + '" ry="' + height * .12 +
      '" fill="none" stroke="#62d7d1" stroke-width="3" opacity=".55"/>', "rotate", 360, 17);
    add("abstract-ring-b", .5, .47, '<ellipse rx="' + width * .3 + '" ry="' + height * .19 +
      '" fill="none" stroke="#e4bd7d" stroke-width="2" stroke-dasharray="9 18" opacity=".5"/>', "rotate", -360, 23);
    for (let i = 0; i < 6; i += 1) {
      add("abstract-orb-" + i, .12 + i * .15, .27 + (i % 2) * .42,
        '<circle r="' + (10 + i * 2) + '" fill="#68d2cd"/><circle r="' + (25 + i * 3) +
        '" fill="#68d2cd" opacity=".17"/>', "orbit", 24 + i * 7, 3.1 + i * .45);
    }
    add("abstract-wave", .5, .79, '<path d="M-300 0 Q-220 -45 -140 0 T20 0 T180 0 T340 0" fill="none" stroke="#f0cd8d" stroke-width="4"/>', "float", 24, 3.6);
  }
  
  // Near-field details provide a separate, higher-parallax plane in every
  // environment. They stay behind the performer but move independently from
  // the slower architecture and atmospheric midground.
  if (theme === "city_night") {
    add("depth-foreground-traffic", .48, .89,
      '<g opacity=".78"><path d="M-230 0 H230" stroke="#e6fff5" stroke-width="5" stroke-linecap="round"/>' +
      '<path d="M-190 0 H190" stroke="#55d8dc" stroke-width="15" stroke-linecap="round" opacity=".3" filter="url(#' + sceneId + '-blur)"/></g>',
      "travel_left", width * .44, 4.9);
    add("depth-foreground-bokeh", .86, .76,
      '<circle r="7" fill="#fff0c8"/><circle r="28" fill="#e8a36d" opacity=".18" filter="url(#' + sceneId + '-blur)"/>',
      "drift", width * .14, 6.4);
  } else if (theme === "forest_dusk") {
    add("depth-foreground-leaf-left", .015, .83,
      '<path d="M-78 8 Q-6 -88 72 -18 Q36 62 -78 8Z" fill="#b6cd86" opacity=".34"/>' +
      '<path d="M-65 5 Q0 -42 56 -20" fill="none" stroke="#d9e8b1" stroke-width="3" opacity=".3"/>',
      "sway", 4.2, 5.1);
    add("depth-foreground-leaf-right", .985, .76,
      '<path d="M-68 -8 Q12 -94 84 -10 Q42 62 -68 -8Z" fill="#79a56c" opacity=".32"/>' +
      '<path d="M-52 -8 Q16 -48 64 -10" fill="none" stroke="#d9e8b1" stroke-width="3" opacity=".28"/>',
      "sway", 3.4, 5.8);
  } else if (theme === "space") {
    add("depth-foreground-dust-left", .13, .75,
      '<g fill="#f1f0ff"><circle cx="-28" cy="-18" r="3"/><circle cx="8" cy="14" r="5" opacity=".72"/>' +
      '<circle cx="34" cy="-28" r="2.5"/><circle cx="-4" cy="-42" r="2" opacity=".64"/></g>',
      "drift", width * .2, 7.2);
    add("depth-foreground-dust-right", .87, .83,
      '<g fill="#d6e9ff"><circle cx="-24" cy="12" r="3"/><circle cx="18" cy="-14" r="4" opacity=".7"/>' +
      '<circle cx="38" cy="30" r="2.5"/><circle cx="-6" cy="-32" r="2" opacity=".62"/></g>',
      "drift", width * .17, 8.4);
  } else if (theme === "concert_stage") {
    add("depth-foreground-stage-glow", .5, .91,
      '<ellipse rx="' + width * .24 + '" ry="' + height * .014 +
      '" fill="#e8c58d" opacity=".22" filter="url(#' + sceneId + '-soft-glow)"/>',
      "float", 12, 5.4);
    add("depth-foreground-audience-glint", .28, .87,
      '<circle r="5" fill="#f5e4c6" opacity=".8"/><circle r="22" fill="#eac990" opacity=".18" filter="url(#' + sceneId + '-soft-glow)"/>',
      "drift", 34, 7.1);
  } else if (theme === "laboratory") {
    add("depth-foreground-measurement-sweep", .5, .9,
      '<g opacity=".32" stroke="#b6f3e6" fill="none"><path d="M-250 0 H250" stroke-width="3"/>' +
      '<path d="M-220 -13 V13 M-165 -8 V8 M-110 -13 V13 M-55 -8 V8 M0 -15 V15 M55 -8 V8 M110 -13 V13 M165 -8 V8 M220 -13 V13" stroke-width="2"/></g>',
      "travel_right", width * .075, 8.2);
    add("depth-foreground-signal", .12, .83,
      '<circle r="5" fill="#b6f3e6"/><circle r="20" fill="none" stroke="#62d7d1" stroke-width="2" opacity=".55"/>',
      "pulse", 9, 2.9);
  } else if (theme === "abstract") {
    add("depth-foreground-wave", .5, .9,
      '<path d="M-340 0 Q-255 -34 -170 0 T0 0 T170 0 T340 0" fill="none" stroke="#f0cd8d" stroke-width="5" opacity=".5"/>' +
      '<path d="M-300 12 Q-225 -11 -150 12 T0 12 T150 12 T300 12" fill="none" stroke="#62d7d1" stroke-width="2" opacity=".34"/>',
      "float", 14, 4.6);
    add("depth-foreground-light", .11, .68,
      '<path d="M-52 0 H52" stroke="#d9fffa" stroke-width="6" stroke-linecap="round" opacity=".55"/>' +
      '<circle r="13" fill="#68d2cd" opacity=".22"/>',
      "travel_right", width * .18, 7.5);
  }


  const defs = '<defs>' +
    '<linearGradient id="' + sceneId + '-sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="' + top + '"/><stop offset="100%" stop-color="' + bottom + '"/></linearGradient>' +
    '<linearGradient id="' + sceneId + '-velvet" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="#120d1b"/><stop offset="34%" stop-color="#3a202c"/><stop offset="52%" stop-color="#211323"/><stop offset="100%" stop-color="#0d0d18"/></linearGradient>' +
    '<radialGradient id="' + sceneId + '-hall-glow" cx="50%" cy="48%" r="62%"><stop offset="0%" stop-color="#e8c58d" stop-opacity=".26"/><stop offset="48%" stop-color="#7ea8aa" stop-opacity=".10"/><stop offset="100%" stop-color="#0a0d18" stop-opacity="0"/></radialGradient>' +
    '<linearGradient id="' + sceneId + '-beam-teal" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#bdf4ef" stop-opacity=".32"/><stop offset="100%" stop-color="#6cabb0" stop-opacity="0"/></linearGradient>' +
    '<linearGradient id="' + sceneId + '-beam-amber" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#ffe5b3" stop-opacity=".34"/><stop offset="100%" stop-color="#c99a65" stop-opacity="0"/></linearGradient>' +
    '<linearGradient id="' + sceneId + '-beam-center" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#f5e8d0" stop-opacity=".16"/><stop offset="100%" stop-color="#d8c09d" stop-opacity="0"/></linearGradient>' +
    '<radialGradient id="' + sceneId + '-floor-wash"><stop offset="0%" stop-color="#e5c48c" stop-opacity=".26"/><stop offset="100%" stop-color="#e5c48c" stop-opacity="0"/></radialGradient>' +
    '<linearGradient id="' + sceneId + '-floor" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#171a25"/><stop offset="100%" stop-color="#05070d"/></linearGradient>' +
    '<filter id="' + sceneId + '-blur" x="-80%" y="-80%" width="260%" height="260%"><feGaussianBlur stdDeviation="9"/></filter>' +
    '<filter id="' + sceneId + '-haze" x="-100%" y="-100%" width="300%" height="300%"><feGaussianBlur stdDeviation="24"/></filter>' +
    '<filter id="' + sceneId + '-soft-glow" x="-120%" y="-120%" width="340%" height="340%"><feGaussianBlur stdDeviation="10"/></filter></defs>';
  return { theme, nodes, base: '<rect width="100%" height="100%" fill="url(#' + sceneId + '-sky)"/>' + base, defs };
}
function objectShape(kind, size, colour) {
  if (kind === "violin") {
    const scale = size / 100;
    return '<g class="stagecraft-violin" transform="scale(' + scale + ')">' +
      '<path d="M0 -52 C-16 -72 -49 -78 -61 -52 C-74 -24 -53 -8 -43 0 C-63 14 -65 42 -44 63 C-25 84 -9 88 0 78 C9 88 25 84 44 63 C65 42 63 14 43 0 C53 -8 74 -24 61 -52 C49 -78 16 -72 0 -52Z" fill="#754126" stroke="' + colour + '" stroke-width="5"/>' +
      '<path d="M0 -50 C-13 -63 -38 -66 -49 -47 M0 -50 C13 -63 38 -66 49 -47 M-43 8 C-55 28 -47 52 -30 67 M43 8 C55 28 47 52 30 67" fill="none" stroke="#d7a56e" stroke-width="2.5" opacity=".72"/>' +
      '<path d="M-8 -54 L-6 -194 Q0 -205 6 -194 L8 -54Z" fill="#2a1712" stroke="#d8aa75" stroke-width="2.5"/>' +
      '<path d="M-4 -58 L-3 -190 M-1 -58 L-1 -190 M2 -58 L2 -190 M5 -58 L5 -190" stroke="#f2e3c6" stroke-width="1.4" opacity=".9"/>' +
      '<path d="M-7 -194 C-18 -208 -12 -225 0 -229 C16 -232 22 -218 12 -207 C5 -200 1 -205 4 -213" fill="none" stroke="' + colour + '" stroke-width="8" stroke-linecap="round"/>' +
      '<path d="M-7 -183 L-18 -178 M7 -183 L18 -178 M-7 -166 L-18 -161 M7 -166 L18 -161" stroke="#d7a56e" stroke-width="5" stroke-linecap="round"/>' +
      '<path d="M-31 -8 C-25 -19 -20 -18 -19 -5 C-19 3 -25 8 -27 18 M31 -8 C25 -19 20 -18 19 -5 C19 3 25 8 27 18" fill="none" stroke="#f0d9b8" stroke-width="4" stroke-linecap="round"/>' +
      '<path d="M-26 -4 Q0 -12 26 -4 Q20 3 0 5 Q-20 3 -26 -4Z" fill="#e2c18e" stroke="#4c2c1d" stroke-width="2"/>' +
      '<path d="M-7 31 Q0 25 7 31 L13 67 Q0 75 -13 67Z" fill="#3a2118" stroke="#d7a56e" stroke-width="2.5"/>' +
      '<circle cx="0" cy="69" r="4" fill="#e5c69b"/>' +
      '<path d="M-4 -224 L-4 66 M-1.3 -224 L-1.3 66 M1.3 -224 L1.3 66 M4 -224 L4 66" stroke="#f2e3c6" stroke-width="1.35" opacity=".9"/>' +
      '</g>';
  }
  if (kind === "scientist") {
    const k = size / 64;
    return '<g transform="scale(' + k + ')" stroke-linecap="round" stroke-linejoin="round">' +
      '<ellipse cx="0" cy="77" rx="31" ry="7" fill="#050a11" opacity=".25"/>' +
      '<path d="M-25 -4 Q-40 15 -34 64 L34 64 Q40 15 25 -4Z" fill="#e6eee9" stroke="#79928e" stroke-width="3"/>' +
      '<path d="M-22 2 L0 29 L22 2 M0 29 L-4 66 M0 29 L4 66" fill="none" stroke="#9bb4af" stroke-width="3"/>' +
      '<path d="M-23 4 L-43 38 L-31 47 L-12 17 M23 4 L43 38 L31 47 L12 17" fill="#d7e5df" stroke="#78938e" stroke-width="4"/>' +
      '<path d="M-13 35 H13 L17 58 H-17Z" fill="#d9ba76" stroke="#8d7950" stroke-width="3"/>' +
      '<rect x="-9" y="10" width="18" height="23" rx="2" fill="#b5d6d2" stroke="#657e7b" stroke-width="2"/>' +
      '<circle cx="0" cy="-28" r="18" fill="#c88f70" stroke="#704f42" stroke-width="3"/>' +
      '<path d="M-18 -30 Q-21 -51 0 -51 Q19 -50 18 -30 L12 -39 Q0 -31 -12 -38Z" fill="#58473f" stroke="#3b342f" stroke-width="3"/>' +
      '<path d="M-10 -28 H-2 M3 -28 H11 M-2 -28 H3" stroke="#4d5552" stroke-width="3"/>' +
      '<circle cx="-6" cy="-28" r="5" fill="none" stroke="#596e70" stroke-width="2"/><circle cx="7" cy="-28" r="5" fill="none" stroke="#596e70" stroke-width="2"/>' +
      '<path d="M-5 -19 Q0 -16 5 -19" fill="none" stroke="#805545" stroke-width="2"/>' +
      '</g>';
  }
  if (kind === "educator") {
    const k = size / 64;
    return '<g transform="scale(' + k + ')" stroke-linecap="round" stroke-linejoin="round">' +
      '<ellipse cx="0" cy="77" rx="31" ry="7" fill="#050a11" opacity=".25"/>' +
      '<path d="M-24 -3 Q-39 14 -34 64 H34 Q39 14 24 -3Z" fill="#486875" stroke="#283f4b" stroke-width="3"/>' +
      '<path d="M-15 -1 L0 18 L15 -1 L7 65 H-7Z" fill="#e6dcc7" stroke="#c4b69c" stroke-width="2"/>' +
      '<path d="M-23 4 L-46 33 L-37 42 L-14 19 M23 4 L43 27 L35 38 L13 17" fill="none" stroke="#c88f70" stroke-width="8"/>' +
      '<path d="M-45 33 L-53 18 M42 27 L50 13" stroke="#c88f70" stroke-width="7"/>' +
      '<rect x="-16" y="23" width="31" height="28" rx="2" fill="#a66c48" stroke="#5e4638" stroke-width="3"/>' +
      '<path d="M0 24 V50 M-11 30 H-3 M4 30 H12 M-11 37 H-3 M4 37 H12" stroke="#f0e0c4" stroke-width="2"/>' +
      '<circle cx="0" cy="-29" r="18" fill="#d39a78" stroke="#795444" stroke-width="3"/>' +
      '<path d="M-19 -30 Q-20 -54 0 -51 Q18 -49 19 -29 L13 -39 Q0 -34 -13 -39Z" fill="#3d3431" stroke="#292525" stroke-width="3"/>' +
      '<circle cx="-6" cy="-29" r="2.2" fill="#2f302f"/><circle cx="7" cy="-29" r="2.2" fill="#2f302f"/>' +
      '<path d="M-6 -19 Q0 -14 6 -19" fill="none" stroke="#855b4a" stroke-width="2.5"/>' +
      '</g>';
  }
  if (kind === "musician") {
    const k = size / 64;
    return '<g transform="scale(' + k + ')" stroke-linecap="round" stroke-linejoin="round">' +
      '<ellipse cx="0" cy="77" rx="31" ry="7" fill="#050a11" opacity=".25"/>' +
      '<path d="M-25 -3 Q-40 12 -34 64 H34 Q40 12 25 -3Z" fill="#483b4d" stroke="#28212c" stroke-width="3"/>' +
      '<path d="M-12 0 L0 18 L12 0 L7 64 H-7Z" fill="#dfc08b" stroke="#987d55" stroke-width="2"/>' +
      '<path d="M-24 2 L-43 31 L-35 42 L-11 17 M24 2 L42 25 L33 36 L11 17" fill="none" stroke="#bd866c" stroke-width="8"/>' +
      '<path d="M-36 40 L-25 48 M34 36 L44 44" stroke="#bd866c" stroke-width="7"/>' +
      '<path d="M-24 -42 Q-11 -56 4 -48 Q18 -44 20 -25 L14 -12 H-19Z" fill="#49352e" stroke="#281e1a" stroke-width="3"/>' +
      '<circle cx="0" cy="-28" r="17" fill="#bd866c" stroke="#704b40" stroke-width="3"/>' +
      '<path d="M-8 -29 H-2 M4 -29 H10" stroke="#3b3230" stroke-width="2.8"/>' +
      '<path d="M-5 -19 Q0 -16 5 -19" fill="none" stroke="#714a3e" stroke-width="2"/>' +
      '<path d="M-45 -1 Q-55 -17 -50 -32 M-51 -32 L-59 -39 M-50 -32 L-41 -39" fill="none" stroke="#d8b16e" stroke-width="3"/>' +
      '</g>';
  }
  if (kind === "microscope") return '<g stroke="' + colour + '" stroke-width="8" stroke-linecap="round" stroke-linejoin="round" fill="none"><path d="M-25 -72 L10 -100 L40 -55 L5 -30Z" fill="#8ca9ad" stroke="#d8e4e0"/><path d="M28 -46 Q72 -12 47 34 Q29 68 -14 66 L-56 66"/><path d="M-5 66 L-5 86 M-48 86 H36 M-32 31 H35" stroke-width="10"/><circle cx="48" cy="34" r="12" fill="#8accc8" stroke="none"/></g>';
  if (kind === "book") return '<g stroke="' + colour + '" stroke-width="5" stroke-linejoin="round"><path d="M-78 -55 Q-34 -72 0 -45 Q34 -72 78 -55 V62 Q35 45 0 72 Q-35 45 -78 62Z" fill="#8d5b3d"/><path d="M0 -45 V72" fill="none" stroke="#e8d4ae"/><path d="M-58 -34 Q-31 -42 -12 -27 M-58 -12 Q-31 -20 -12 -5 M12 -27 Q34 -42 58 -34 M12 -5 Q34 -20 58 -12" fill="none" stroke="#f4e8ce" stroke-width="4"/></g>';
  if (kind === "lightbulb") return '<g stroke="' + colour + '" stroke-width="7" stroke-linecap="round" stroke-linejoin="round" fill="none"><path d="M-43 -12 A43 43 0 1 1 43 -12 Q39 20 19 39 V52 H-19 V39 Q-39 20 -43 -12Z" fill="#f3d48c" stroke="#fff0bd"/><path d="M-20 52 H20 M-17 65 H17 M-11 77 H11 M-20 -4 L0 22 L20 -4" stroke="#a76c34"/><path d="M0 -78 V-96 M-75 -48 L-91 -59 M75 -48 L91 -59 M-82 10 H-99 M82 10 H99"/></g>';
  if (kind === "smartphone") return '<g stroke="' + colour + '" stroke-width="7" stroke-linejoin="round"><rect x="-48" y="-86" width="96" height="172" rx="15" fill="#293d50"/><rect x="-36" y="-65" width="72" height="125" rx="5" fill="#8fd1d1" stroke="#d5f4ee" stroke-width="3"/><circle cx="0" cy="73" r="5" fill="#f0d29a" stroke="none"/><path d="M-12 -74 H12" stroke="#d8e4e0" stroke-width="4"/></g>';
  if (kind === "laptop") return '<g stroke="' + colour + '" stroke-width="7" stroke-linejoin="round"><rect x="-70" y="-72" width="140" height="104" rx="8" fill="#334b5c"/><rect x="-58" y="-60" width="116" height="80" rx="3" fill="#82c5c9" stroke="#d7f0e7" stroke-width="3"/><path d="M-88 42 H88 L73 59 H-73Z" fill="#aab9bf"/><path d="M-27 50 H27" stroke="#697c86" stroke-width="4"/></g>';
  if (kind === "camera") return '<g stroke="' + colour + '" stroke-width="7" stroke-linejoin="round"><path d="M-82 -42 H-45 L-27 -65 H24 L42 -42 H82 Q92 -42 92 -30 V55 Q92 68 80 68 H-80 Q-92 68 -92 55 V-30Q-92 -42 -82 -42Z" fill="#344857"/><circle r="43" fill="#172b39" stroke="#d4b27d" stroke-width="8"/><circle r="23" fill="#7fc6ca"/><circle r="9" fill="#e8f4e7" stroke="none"/><path d="M-63 -20 H-46" stroke="#f2d39a" stroke-width="7"/></g>';
  if (kind === "atom") return '<g fill="none" stroke="' + colour + '" stroke-width="5"><ellipse rx="83" ry="31"/><ellipse rx="83" ry="31" transform="rotate(60)"/><ellipse rx="83" ry="31" transform="rotate(120)"/><circle r="15" fill="#f0cb83" stroke="#fff0be"/><circle cx="82" cy="0" r="9" fill="#87d8d0" stroke="none"/></g>';
  if (kind === "dna") return '<g fill="none" stroke-width="7" stroke-linecap="round"><path d="M-35 -82 C65 -48 -65 -20 35 10 S65 48 -35 82" stroke="#76c8c1"/><path d="M35 -82 C-65 -48 65 -20 -35 10 S-65 48 35 82" stroke="' + colour + '"/><path d="M-21 -65 H21 M-5 -37 H5 M-22 -8 H22 M-6 21 H6 M-22 49 H22 M-18 72 H18" stroke="#e5d1a7" stroke-width="5"/></g>';
  if (kind === "plant") return '<g stroke="' + colour + '" stroke-width="6" stroke-linejoin="round" stroke-linecap="round"><path d="M-50 24 H50 L38 86 H-38Z" fill="#a86d48"/><path d="M0 25 V-66 M0 -18 Q-52 -64 -70 -30 Q-50 6 0 -4 M0 -38 Q45 -90 72 -57 Q61 -19 0 -22" fill="#6d9f6e"/><path d="M0 -50 L-35 -37 M0 -62 L45 -48" fill="none" stroke="#c3d89b" stroke-width="4"/></g>';
  if (kind === "clock") return '<g stroke="' + colour + '" stroke-width="7" fill="#e8e0c9"><circle r="82"/><circle r="6" fill="#7d5c3e" stroke="none"/><path d="M0 -58 V0 L43 24" fill="none" stroke="#493d35" stroke-width="9" stroke-linecap="round"/><path d="M0 -68 V-76 M68 0 H76 M0 68 V76 M-68 0 H-76" stroke="#493d35" stroke-width="6"/></g>';
  if (kind === "house") return '<g stroke="' + colour + '" stroke-width="7" stroke-linejoin="round"><path d="M-88 -8 L0 -82 L88 -8 V78 H-88Z" fill="#bd885e"/><path d="M-24 78 V22 Q0 -3 24 22 V78Z" fill="#4d3a33"/><rect x="-66" y="5" width="29" height="28" fill="#a8d4d1"/><rect x="37" y="5" width="29" height="28" fill="#a8d4d1"/><path d="M-100 -5 L0 -94 L100 -5" fill="none" stroke="#e6c18c" stroke-width="12"/></g>';
  if (kind === "car") return '<g stroke="' + colour + '" stroke-width="7" stroke-linejoin="round"><path d="M-91 16 L-75 -31 Q-67 -54 -40 -54 H35 Q58 -54 72 -28 L91 16 V50 H-91Z" fill="#527f8a"/><path d="M-51 -42 H-7 V-3 H-67Z M3 -42 H36 Q50 -41 62 -3 H3Z" fill="#b7dddd" stroke-width="4"/><circle cx="-54" cy="49" r="20" fill="#263541"/><circle cx="54" cy="49" r="20" fill="#263541"/><circle cx="-54" cy="49" r="8" fill="#c4d0cf" stroke="none"/><circle cx="54" cy="49" r="8" fill="#c4d0cf" stroke="none"/></g>';
  if (kind === "magnifying_glass") return '<g fill="none" stroke="' + colour + '" stroke-width="13" stroke-linecap="round"><circle cx="-18" cy="-22" r="58" fill="#8fc9c8" fill-opacity=".22"/><path d="M24 23 L84 83" stroke="#c08b5e" stroke-width="21"/><path d="M-45 -36 Q-15 -70 14 -43" stroke="#eff4e8" stroke-width="5"/></g>';
  if (kind === "music_note") return '<text x="0" y="0" text-anchor="middle" fill="' + colour + '" font-size="' + size * 2 + '" font-family="serif">♪</text>';
  if (kind === "light_streak") return '<path d="M-' + size * 2 + ' 0 H' + size * 2 + '" stroke="' + colour + '" stroke-width="' + Math.max(3, size * .16) + '" stroke-linecap="round"/>';
  if (kind === "leaf") return '<path d="M-' + size + ' 0 Q0 -' + size + ' ' + size + ' -' + size * .3 + ' Q' + size * .4 + ' ' + size + ' -' + size + ' 0Z" fill="' + colour + '"/>';
  if (kind === "spark") return '<path d="M0 -' + size + ' L' + size * .2 + ' -' + size * .2 + ' L' + size + ' 0 L' + size * .2 + ' ' + size * .2 + ' L0 ' + size + ' L-' + size * .2 + ' ' + size * .2 + ' L-' + size + ' 0 L-' + size * .2 + ' -' + size * .2 + 'Z" fill="' + colour + '"/>';
  if (kind === "gear") {
    const pts = Array.from({length:24}, (_v,i) => {
      const r = i % 2 ? size * .78 : size, a = Math.PI * 2 * i / 24 - Math.PI / 2;
      return (Math.cos(a) * r).toFixed(1) + "," + (Math.sin(a) * r).toFixed(1);
    });
    return '<polygon points="' + pts.join(" ") + '" fill="' + colour + '" opacity=".8"/><circle r="' + size * .28 + '" fill="#132738"/>';
  }
  if (kind === "ring") return '<ellipse rx="' + size + '" ry="' + size * .42 + '" fill="none" stroke="' + colour + '" stroke-width="5"/>';
  if (kind === "comet") return '<path d="M-' + size * 2.5 + ' 0 Q-' + size + ' -' + size * .7 + ' 0 0" stroke="' + colour + '" stroke-width="7" fill="none" opacity=".6"/><circle r="' + size * .22 + '" fill="#fff"/>';
  if (kind === "orb") return '<circle r="' + size + '" fill="' + colour + '" opacity=".24"/><circle r="' + size * .35 + '" fill="' + colour + '"/>';
  return '<circle r="' + size + '" fill="' + colour + '"/><circle r="' + size * 2 + '" fill="none" stroke="' + colour + '" stroke-opacity=".35" stroke-width="2"/>';
}
function allSceneNodes(scene, width, height) {
  if (!scene?.stagecraft) return { env: null, objects: [] };
  if (typeof scene.stagecraft !== "object" || Array.isArray(scene.stagecraft)) throw new TypeError("Stagecraft config must be an object.");
  const env = environmentFor(scene, width, height);
  const rawObjects = scene.stagecraft.objects || [];
  const rawImages = scene.stagecraft.image_assets || [];
  if (!Array.isArray(rawObjects) || !Array.isArray(rawImages) ||
      rawObjects.length + rawImages.length > 24) {
    throw new TypeError("A stagecraft scene may contain at most 24 moving objects and image assets.");
  }
  const raw = [
    ...rawObjects,
    ...rawImages.map(item => ({ ...item, kind: "image_asset" }))
  ];
  const seen = new Set();
  const objects = raw.map(item => {
    if (!item || typeof item !== "object") throw new TypeError("Every moving object must be an object.");
    const key = safeId(item.id);
    if (seen.has(key)) throw new TypeError("Stagecraft object IDs must be unique: " + key);
    seen.add(key);
    const kind = String(item.kind || "particle").toLowerCase();
    const motion = String(item.motion || "float").toLowerCase();
    if (!KINDS.has(kind)) throw new TypeError("Unsupported stagecraft object kind: " + kind);
    if (!MOTIONS.has(motion)) throw new TypeError("Unsupported stagecraft object motion: " + motion);
    const colour = color(item.color, "#79d6d0");
    const size = bounded(item.size, 24, 8, 260);
    const depthPlane = String(item.depth_plane || "midground").toLowerCase();
    if (!["background", "midground", "foreground"].includes(depthPlane)) {
      throw new TypeError("Stagecraft object depth_plane must be background, midground or foreground.");
    }
    const imageSrc = kind === "image_asset" ? safeImageAssetPath(item.image_src) : "";
    if (kind !== "image_asset" && item.image_src != null) {
      throw new TypeError("Only image_asset stagecraft objects may declare image_src.");
    }
    const node = createNode(
      safeId(scene.id), "object-" + key,
      bounded(item.x, .5, 0, 1) * width,
      bounded(item.y, .5, 0, 1) * height,
      kind === "image_asset" ? "" : objectShape(kind, size, colour),
      motion,
      bounded(item.amplitude, Math.max(16, size), 2, Math.max(width, height) * .8),
      bounded(item.period_seconds, 3.5, .6, 30),
      depthPlane
    );
    if (imageSrc) {
      node.imageSrc = imageSrc;
      node.imageSize = size;
    }
    return node;
  });
  return { env, objects };
}
export function stagecraftMotionNodeIds(scene) {
  if (!scene?.stagecraft) return [];
  const { env, objects } = allSceneNodes(scene, 720, 1280);
  return [...env.nodes, ...objects].map(item => item.id);
}
export function stagecraftNodeCounts(scene) {
  if (!scene?.stagecraft) return {
    environment: 0, objects: 0, background_depth: 0, midground_depth: 0,
    foreground_depth: 0, total: 0
  };
  const { env, objects } = allSceneNodes(scene, 720, 1280);
  const nodes = [...env.nodes, ...objects];
  return {
    environment: env.nodes.length,
    objects: objects.length,
    background_depth: 1 + nodes.filter(item => item.depthPlane === "background").length,
    midground_depth: nodes.filter(item => item.depthPlane === "midground").length,
    foreground_depth: nodes.filter(item => item.depthPlane === "foreground").length,
    total: nodes.length
  };
}
export function renderStagecraftMarkup(scene, width = 720, height = 1280, sceneIndex = 0) {
  if (!scene?.stagecraft) return "";
  const { env, objects } = allSceneNodes(scene, width, height);
  const nodes = [...env.nodes, ...objects];
  const sceneId = safeId(scene.id);
  const start = Math.max(0, Number(scene.start) || 0);
  const duration = Math.max(.1, Number(scene.duration) || 1);
  const elementId = sceneId + "-stagecraft";
  const depthPlane = (plane, content) =>
    '<g class="stagecraft-depth-plane stagecraft-depth-plane--' + plane +
    '" data-depth-plane="' + plane + '" id="' + sceneId + '-stagecraft-plane-' + plane + '">' +
    content + '</g>';
  const svgNodes = nodes.filter(item => !item.imageSrc);
  const background = depthPlane("background",
    env.base + svgNodes.filter(item => item.depthPlane === "background").map(nodeMarkup).join(""));
  const midground = depthPlane("midground",
    svgNodes.filter(item => item.depthPlane === "midground").map(nodeMarkup).join(""));
  const svgMarkup = '<div class="clip scene-stagecraft scene-stagecraft--' + env.theme +
    '" id="' + elementId + '" data-start="' + start + '" data-duration="' + duration +
    '" data-track-index="' + (5 + sceneIndex * 10) + '" aria-hidden="true">' +
    '<svg viewBox="0 0 ' + width + ' ' + height + '" preserveAspectRatio="xMidYMid slice">' +
    env.defs + background + midground + '</svg></div>';
  const imageNodes = objects.filter(item => item.imageSrc);
  const imageMarkup = ["background", "midground", "foreground"].map((plane, planeIndex) => {
    const planeItems = imageNodes.filter(item => item.depthPlane === plane);
    if (!planeItems.length) return "";
    const imageItems = planeItems.map(item => {
      const side = item.imageSize * 2;
      return '<div class="stagecraft-image-position" style="left:' + item.x.toFixed(1) +
        'px;top:' + item.y.toFixed(1) + 'px;width:' + side.toFixed(1) +
        'px;height:' + side.toFixed(1) + 'px"><img class="stagecraft-image-node" id="' +
        escape(item.id) + '" src="' + escape(item.imageSrc) +
        '" alt="" draggable="false"></div>';
    }).join("");
    return '<div class="clip scene-stagecraft-images scene-stagecraft-images--' + plane +
      '" id="' + sceneId + '-stagecraft-images-' + plane +
      '" data-start="' + start + '" data-duration="' + duration +
      '" data-track-index="' + (6 + sceneIndex * 10 + planeIndex) + '" aria-hidden="true">' +
      imageItems + '</div>';
  }).join("");
  return svgMarkup + imageMarkup;
}
export function renderStagecraftForegroundMarkup(scene, width = 720, height = 1280, sceneIndex = 0) {
  if (!scene?.stagecraft) return "";
  const { env, objects } = allSceneNodes(scene, width, height);
  const sceneId = safeId(scene.id), start = Math.max(0, Number(scene.start) || 0),
    duration = Math.max(.1, Number(scene.duration) || 1);
  const foregroundNodes = [...env.nodes, ...objects]
    .filter(item => item.depthPlane === "foreground" && !item.imageSrc);
  const foregroundPlane = foregroundNodes.length
    ? '<svg viewBox="0 0 ' + width + ' ' + height + '" preserveAspectRatio="xMidYMid slice">' +
      env.defs + '<g class="stagecraft-depth-plane stagecraft-depth-plane--foreground" ' +
      'data-depth-plane="foreground" id="' + sceneId + '-stagecraft-plane-foreground">' +
      foregroundNodes.map(nodeMarkup).join("") + '</g></svg>'
    : "";

  let audienceMarkup = "";
  if (String(scene.stagecraft.environment || "").toLowerCase() === "concert_stage") {
    const audience = [[-26,1192,78,94],[78,1214,76,82],[198,1195,82,98],[324,1221,74,76],[455,1198,84,92],[584,1214,78,82],[706,1190,82,98]];
    const silhouettes = audience.map(([cx,cy,rx,ry],i) => {
      const hx=cx+(i%2?6:-4),hy=cy-ry*.55;
      return '<ellipse cx="'+hx+'" cy="'+hy+'" rx="'+(17+i%3*2)+'" ry="'+(21+i%2*2)+'"/>' +
        '<path d="M'+(cx-rx)+' '+height+' Q'+(cx-rx*.96)+' '+(cy-10)+' '+cx+' '+(cy-8)+' Q'+(cx+rx*.96)+' '+(cy-10)+' '+(cx+rx)+' '+height+'Z"/>';
    }).join("");
    const bokeh = [[40,1100,3],[142,1121,2],[283,1106,3],[505,1108,2],[642,1124,3],[690,1088,2]]
      .map(([x,y,r],i)=>'<circle cx="'+x+'" cy="'+y+'" r="'+r+'" fill="'+(i%2?"#c9e6df":"#e9c891")+'" opacity=".52"/>').join("");
    audienceMarkup =
      '<svg viewBox="0 0 '+width+' '+height+'" preserveAspectRatio="xMidYMid slice"><defs>' +
      '<linearGradient id="'+sceneId+'-audience-fade" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#070912" stop-opacity="0"/><stop offset="58%" stop-color="#070912" stop-opacity=".46"/><stop offset="100%" stop-color="#02040a" stop-opacity=".98"/></linearGradient>' +
      '<filter id="'+sceneId+'-audience-soft" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="3.2"/></filter></defs>' +
      '<g fill="#03050b" opacity=".9" filter="url(#'+sceneId+'-audience-soft)">'+silhouettes+'</g>' +
      '<rect x="0" y="'+height*.84+'" width="'+width+'" height="'+height*.16+'" fill="url(#'+sceneId+'-audience-fade)"/>' +
      '<g filter="url(#'+sceneId+'-audience-soft)">'+bokeh+'</g></svg>';
  }
  if (!foregroundPlane && !audienceMarkup) return "";
  return '<div class="clip scene-stagecraft-foreground" id="'+sceneId+
    '-stagecraft-foreground" data-start="'+start+'" data-duration="'+duration+
    '" data-track-index="'+(9+sceneIndex*10)+'" aria-hidden="true">' +
    foregroundPlane + audienceMarkup + '</div>';
}

function motionFrames(type, amount) {
  const a = Math.max(2, Number(amount) || 16);
  switch (type) {
    case "float": case "bob":
      return ["translate(0px, " + a + "px) rotate(-1deg)", "translate(" + a * .15 + "px, -" + a + "px) rotate(1deg)", "translate(0px, " + a + "px) rotate(-1deg)"];
    case "drift":
      return ["translateX(-" + a + "px)", "translateX(" + a + "px)", "translateX(-" + a + "px)"];
    case "orbit":
      return ["rotate(0deg) translateX(" + a + "px)", "rotate(180deg) translateX(" + a + "px)", "rotate(360deg) translateX(" + a + "px)"];
    case "rotate":
      return ["rotate(0deg)", "rotate(180deg)", "rotate(360deg)"];
    case "pulse": case "flicker":
      return ["scale(.78)", "scale(1.18)", "scale(.78)"];
    case "sway":
      return ["rotate(-" + a * .6 + "deg)", "rotate(" + a * .6 + "deg)", "rotate(-" + a * .6 + "deg)"];
    case "travel_left":
      return ["translateX(" + a + "px)", "translateX(-" + a + "px)", "translateX(" + a + "px)"];
    case "travel_right":
      return ["translateX(-" + a + "px)", "translateX(" + a + "px)", "translateX(-" + a + "px)"];
    default:
      return ["translateY(" + a + "px)", "translateY(-" + a + "px)", "translateY(" + a + "px)"];
  }
}
export function buildStagecraftMotion(scene, { fps = 25, width = 720, height = 1280 } = {}) {
  if (!scene?.stagecraft) return [];
  const { env, objects } = allSceneNodes(scene, width, height);
  const start = Math.max(0, Number(scene.start) || 0);
  const duration = Math.max(.1, Number(scene.duration) || 1);
  const sceneEnd = start + duration;
  const cues = scene.stagecraft.music_sync_cues || [];
  if (!Array.isArray(cues) || cues.length > 24) {
    throw new TypeError("A stagecraft scene may contain at most 24 music-sync cues.");
  }
  const musicTracks = cues.map((cue, index) => {
    const time = Number(cue?.time_seconds);
    const event = String(cue?.event || "").trim();
    const reason = String(cue?.reason || "").trim();
    if (!Number.isFinite(time) || time < start - 0.001 || time >= sceneEnd - 0.08 || !event || !reason) {
      throw new TypeError("Music-sync cues must have an event and reason, and occur inside the animated scene.");
    }
    if (!objects.length) {
      throw new TypeError("Music-sync cues require at least one authored moving stagecraft object.");
    }
    const target = objects[index % objects.length].id;
    const requested = Number(cue.requested_time_seconds);
    const alignmentError = Number(cue.alignment_error_seconds);
    const timingSource = String(cue.timing_source || "");
    if (
      !Number.isFinite(requested) || !Number.isFinite(alignmentError)
      || alignmentError < 0 || alignmentError > 0.45
      || ![
        "decoded_audio_beat_grid",
        "decoded_audio_phase_grid",
        "decoded_audio_onset",
        "verified_audio_arrangement_event_map",
        "preview_generated_beat_grid"
      ].includes(timingSource)
    ) {
      throw new TypeError("Music-sync cue must be aligned to a measured audio beat or onset.");
    }
    return {
      target,
      property: "filter",
      start: time,
      duration: Math.min(0.42, sceneEnd - time),
      easing: "ease-out",
      offsets: [0, .2, .68, 1],
      loop: false,
      values: [
        "brightness(1)",
        "brightness(1.85) saturate(1.2)",
        "brightness(1.14) saturate(1.04)",
        "brightness(1)"
      ],
      music_sync_event: event,
      music_sync_reason: reason,
      music_sync_timing_source: timingSource,
      music_sync_alignment_error_seconds: alignmentError
    };
  });
  const ambientTracks = [...env.nodes, ...objects].flatMap(item => {
    const base = {
      target: item.id,
      start,
      duration: Math.max(1 / Math.max(1, fps), Math.min(duration, item.period)),
      easing: "ease-in-out",
      offsets: [0, .5, 1],
      loop: true
    };
    const tracks = [{ ...base, property: "transform", values: motionFrames(item.motion, item.amplitude) }];
    if (item.motion === "pulse" || item.motion === "flicker") {
      tracks.push({ ...base, property: "opacity", values: item.motion === "flicker" ? [.24, 1, .34] : [.6, 1, .6] });
    }
    return tracks;
  });
  return [...ambientTracks, ...musicTracks];
}
