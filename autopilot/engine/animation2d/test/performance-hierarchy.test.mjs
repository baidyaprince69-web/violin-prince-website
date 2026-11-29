import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { compileMotionTracks } from "../src/motion-build.mjs";

const performanceSpec = JSON.parse(readFileSync(
  new URL("../../assets/characters/violin-prince-performance-rig-review/performance-character-spec.json", import.meta.url),
  "utf8"
));


function parseMatrix(value) {
  const match = /^matrix\(([^)]+)\)$/.exec(String(value));
  assert.ok(match,"expected a CSS matrix transform");
  return match[1].split(",").map(Number);
}

function globalMatrix(track, layer, index) {
  const [a,b,c,d,e,f]=parseMatrix(track.values[index]);
  const x=Number(layer.x), y=Number(layer.y);
  return [a,b,c,d,x+e-a*x-c*y,y+f-b*x-d*y];
}

function transformPoint(matrix, point) {
  const [a,b,c,d,e,f]=matrix;
  return {x:a*point.x+c*point.y+e,y:b*point.x+d*point.y+f};
}

function assertJointContinuity(tracks, sceneId, parentId, childId, anchor) {
  const characterId=performanceSpec.id;
  const byId=new Map(performanceSpec.layers.map(layer=>[layer.id,layer]));
  const target=id=>sceneId+"-"+characterId+"-part-"+id;
  const parentTrack=tracks.find(track=>track.target===target(parentId) && track.property==="transform");
  const childTrack=tracks.find(track=>track.target===target(childId) && track.property==="transform");
  assert.ok(parentTrack,"missing parent motion track: "+parentId);
  assert.ok(childTrack,"missing child motion track: "+childId);
  const frame=Math.min(
    Math.floor(parentTrack.values.length*0.57),
    Math.floor(childTrack.values.length*0.57)
  );
  const parentPoint=transformPoint(globalMatrix(parentTrack,byId.get(parentId),frame),anchor);
  const childPoint=transformPoint(globalMatrix(childTrack,byId.get(childId),frame),anchor);
  const gap=Math.hypot(parentPoint.x-childPoint.x,parentPoint.y-childPoint.y);
  assert.ok(gap<0.01,
    sceneId+" joint gap "+parentId+" -> "+childId+" is "+gap.toFixed(5)+"px");
}

function makeCharacter(overrides = {}) {
  const ids = [
    "torso_jacket", "head_neck", "pelvis",
    "bow_upper_arm", "bow_forearm", "bow_grip", "bow",
    "violin_upper_arm", "violin_forearm", "violin_grip", "violin_body",
    "left_leg", "right_leg"
  ];
  const layers = ids.map((id, index) => ({
    id,
    role: id,
    src: id + ".png",
    x: 20 + (index % 4) * 30,
    y: 20 + Math.floor(index / 4) * 45,
    width: 40,
    height: 50,
    pivot_x: 0.5,
    pivot_y: 0.5,
    z_index: index + 1
  }));
  const nodes = [
    { id:"torso_jacket", parent:null, pivot:{x:100,y:135} },
    { id:"head_neck", parent:"torso_jacket", pivot:{x:100,y:60} },
    { id:"pelvis", parent:"torso_jacket", pivot:{x:100,y:180} },
    { id:"left_leg", parent:"pelvis", pivot:{x:78,y:198} },
    { id:"right_leg", parent:"pelvis", pivot:{x:122,y:198} },
    { id:"bow_upper_arm", parent:"torso_jacket", pivot:{x:65,y:95} },
    { id:"bow_forearm", parent:"bow_upper_arm", pivot:{x:74,y:145} },
    { id:"bow_grip", parent:"bow_forearm", pivot:{x:102,y:152} },
    { id:"bow", parent:"bow_grip", pivot:{x:102,y:152} },
    { id:"violin_upper_arm", parent:"torso_jacket", pivot:{x:135,y:95} },
    { id:"violin_forearm", parent:"violin_upper_arm", pivot:{x:145,y:140} },
    { id:"violin_grip", parent:"violin_forearm", pivot:{x:166,y:145} },
    { id:"violin_body", parent:"violin_grip", pivot:{x:166,y:145} }
  ];
  return {
    id:"violin-prince-performance",
    canvas:{width:200,height:300},
    layers,
    expressions:{},
    performance_hierarchy:{enabled:true,nodes},
    gestures:{
      violin_bow:{
        bow_upper_arm:{rotate:[0,5,0]},
        bow_forearm:{rotate:[0,-22,10,-18,0]},
        bow_grip:{rotate:[0,4,-3,4,0]},
        violin_upper_arm:{rotate:[0,2,-2,0]},
        violin_forearm:{rotate:[0,1,-1,1,0]},
        violin_grip:{rotate:[0,1,-1,1,0]}
      },
      idle_performance:{
        torso_jacket:{rotate:[0,-1,1,0]},
        head_neck:{rotate:[0,-1.5,1.5,0]}
      }
    },
    scene_actions:{
      "scene-bow":{gesture:"violin_bow",loop:true,cycle_duration_seconds:1.4},
      "scene-idle":{gesture:"idle_performance",loop:true,cycle_duration_seconds:2.0}
    },
    ...overrides
  };
}

function projectFor(character, sceneId="scene-bow") {
  return {
    fps:25,
    width:200,
    height:300,
    scenes:[{id:sceneId,start:0,duration:2}],
    characters:[character]
  };
}

test("bowing motion propagates through shoulder, elbow, wrist and the attached bow", () => {
  const tracks=compileMotionTracks(projectFor(makeCharacter()),{fps:25});
  const targets=new Set(tracks.filter(t=>t.property==="transform").map(t=>t.target));
  for(const id of [
    "scene-bow-violin-prince-performance-part-bow_upper_arm",
    "scene-bow-violin-prince-performance-part-bow_forearm",
    "scene-bow-violin-prince-performance-part-bow_grip",
    "scene-bow-violin-prince-performance-part-bow"
  ]) assert.ok(targets.has(id), "missing articulated target "+id);

  const bow=tracks.find(t=>t.target==="scene-bow-violin-prince-performance-part-bow");
  assert.ok(bow.values.some(value=>value!==bow.values[0]),
    "the bow must inherit the gripping hand's movement");
});

test("violin and hand stay in the same wrist-attached hierarchy", () => {
  const tracks=compileMotionTracks(projectFor(makeCharacter()),{fps:25});
  const targets=new Set(tracks.filter(t=>t.property==="transform").map(t=>t.target));
  for(const id of [
    "scene-bow-violin-prince-performance-part-violin_upper_arm",
    "scene-bow-violin-prince-performance-part-violin_forearm",
    "scene-bow-violin-prince-performance-part-violin_grip",
    "scene-bow-violin-prince-performance-part-violin_body"
  ]) assert.ok(targets.has(id), "missing articulated target "+id);
});

test("unmoved hip and leg chain stays static during an arm-only bowing action", () => {
  const tracks=compileMotionTracks(projectFor(makeCharacter()),{fps:25});
  const targets=new Set(tracks.filter(t=>t.property==="transform").map(t=>t.target));
  assert.ok(!targets.has("scene-bow-violin-prince-performance-part-pelvis"));
  assert.ok(!targets.has("scene-bow-violin-prince-performance-part-left_leg"));
  assert.ok(!targets.has("scene-bow-violin-prince-performance-part-right_leg"));
});

test("pelvis rotation propagates to both legs", () => {
  const character=makeCharacter({
    gestures:{body_sway:{
      pelvis:{rotate:[0,-4,4,0]},
    }},
    scene_actions:{"scene-hips":{gesture:"body_sway",loop:true,cycle_duration_seconds:2}}
  });
  const tracks=compileMotionTracks(projectFor(character,"scene-hips"),{fps:25});
  const targets=new Set(tracks.filter(t=>t.property==="transform").map(t=>t.target));
  for(const id of [
    "scene-hips-violin-prince-performance-part-pelvis",
    "scene-hips-violin-prince-performance-part-left_leg",
    "scene-hips-violin-prince-performance-part-right_leg"
  ]) assert.ok(targets.has(id), "hip motion must propagate to "+id);
});

test("actual Violin Prince performance profile drives both arms and attached props", () => {
  const project = {
    fps: 25,
    width: performanceSpec.canvas.width,
    height: performanceSpec.canvas.height,
    scenes: [
      { id:"scene-bow-cycle", start:0, duration:3 },
      { id:"scene-hip-sway", start:3, duration:2.5 }
    ],
    characters:[performanceSpec]
  };
  const tracks=compileMotionTracks(project,{fps:25});
  const targets=new Set(tracks.filter(t=>t.property==="transform").map(t=>t.target));
  for(const id of [
    "scene-bow-cycle-violin-prince-performance-part-bow_upper_arm",
    "scene-bow-cycle-violin-prince-performance-part-bow_forearm",
    "scene-bow-cycle-violin-prince-performance-part-bow_grip",
    "scene-bow-cycle-violin-prince-performance-part-bow",
    "scene-bow-cycle-violin-prince-performance-part-violin_upper_arm",
    "scene-bow-cycle-violin-prince-performance-part-violin_forearm",
    "scene-bow-cycle-violin-prince-performance-part-violin_grip",
    "scene-bow-cycle-violin-prince-performance-part-violin_body"
  ]) assert.ok(targets.has(id),"actual profile missing "+id);
  for(const id of [
    "scene-hip-sway-violin-prince-performance-part-pelvis",
    "scene-hip-sway-violin-prince-performance-part-left_thigh",
    "scene-hip-sway-violin-prince-performance-part-left_shin",
    "scene-hip-sway-violin-prince-performance-part-right_thigh",
    "scene-hip-sway-violin-prince-performance-part-right_shin"
  ]) assert.ok(targets.has(id),"hip chain missing "+id);
});

test("actual profile animates bowing parts with changing transforms, not static tracks", () => {
  const project = {
    fps: 25,
    width: performanceSpec.canvas.width,
    height: performanceSpec.canvas.height,
    scenes: [{ id:"scene-bow-cycle", start:0, duration:3 }],
    characters:[performanceSpec]
  };
  const tracks=compileMotionTracks(project,{fps:25}).filter(t=>t.property==="transform");
  const byTarget=new Map(tracks.map(t=>[t.target,t]));
  for(const part of [
    "bow_upper_arm","bow_forearm","bow_grip","bow",
    "violin_upper_arm","violin_forearm","violin_grip","violin_body"
  ]) {
    const id="scene-bow-cycle-violin-prince-performance-part-"+part;
    const track=byTarget.get(id);
    assert.ok(track,"missing "+id);
    assert.ok(track.values.some(value=>value!==track.values[0]),
      part+" must visibly change during the bowing scene");
  }
});

test("actual profile animates head turn and hip sway across their parent chains", () => {
  const scenes=[
    {id:"scene-head-turn",start:0,duration:1.5},
    {id:"scene-hip-sway",start:1.5,duration:2.5}
  ];
  const project={
    fps:25,width:performanceSpec.canvas.width,height:performanceSpec.canvas.height,
    scenes,characters:[performanceSpec]
  };
  const tracks=compileMotionTracks(project,{fps:25}).filter(t=>t.property==="transform");
  const byTarget=new Map(tracks.map(t=>[t.target,t]));
  for(const [sceneId,parts] of [
    ["scene-head-turn",["head_neck","torso_jacket"]],
    ["scene-hip-sway",["pelvis","left_thigh","left_shin","right_thigh","right_shin","torso_jacket"]]
  ]) {
    for(const part of parts) {
      const id=sceneId+"-violin-prince-performance-part-"+part;
      const track=byTarget.get(id);
      assert.ok(track,"missing "+id);
      assert.ok(track.values.some(value=>value!==track.values[0]),
        sceneId+" must visibly change "+part);
    }
  }
});

test("actual profile knee-bend scene rotates both shin layers at the knee pivots", () => {
  const project = {
    fps: 25,
    width: performanceSpec.canvas.width,
    height: performanceSpec.canvas.height,
    scenes: [{ id:"scene-knee-bend", start:0, duration:2 }],
    characters:[performanceSpec]
  };
  const tracks=compileMotionTracks(project,{fps:25}).filter(t=>t.property==="transform");
  const byTarget=new Map(tracks.map(t=>[t.target,t]));
  for(const part of ["left_shin","right_shin"]) {
    const id="scene-knee-bend-violin-prince-performance-part-"+part;
    const track=byTarget.get(id);
    assert.ok(track,"missing "+id);
    assert.ok(track.values.some(value=>value!==track.values[0]),
      part+" must visibly flex during the knee-bend scene");
  }
});


test("bow hand uses a wrist pivot while the bow prop uses a separate grip-contact pivot", () => {
  const nodes=new Map(performanceSpec.performance_hierarchy.nodes.map(node=>[node.id,node]));
  assert.deepEqual(nodes.get("bow_grip").pivot,{x:642.18,y:269.35});
  assert.deepEqual(nodes.get("bow").pivot,{x:669,y:263});
  assert.notDeepEqual(nodes.get("bow_grip").pivot,nodes.get("bow").pivot);
  const project = {
    fps:25,
    width:performanceSpec.canvas.width,
    height:performanceSpec.canvas.height,
    scenes:[{id:"scene-bow-cycle",start:0,duration:3}],
    characters:[performanceSpec]
  };
  const tracks=compileMotionTracks(project,{fps:25});
  assertJointContinuity(tracks,"scene-bow-cycle","bow_forearm","bow_grip",{x:642.18,y:269.35});
  assertJointContinuity(tracks,"scene-bow-cycle","bow_grip","bow",{x:669,y:263});
});

test("actual full-body pivots remain connected through arm prop and knee chains", () => {
  const project = {
    fps:25,
    width:performanceSpec.canvas.width,
    height:performanceSpec.canvas.height,
    scenes:[
      {id:"scene-bow-cycle",start:0,duration:3},
      {id:"scene-hip-sway",start:3,duration:2.5}
    ],
    characters:[performanceSpec]
  };
  const tracks=compileMotionTracks(project,{fps:25});
  const jointChecks=[
    ["scene-bow-cycle","torso_jacket","head_neck",{x:702.43,y:206.10}],
    ["scene-bow-cycle","torso_jacket","pelvis",{x:676,y:420}],
    ["scene-bow-cycle","torso_jacket","bow_upper_arm",{x:607.76,y:164.17}],
    ["scene-bow-cycle","bow_upper_arm","bow_forearm",{x:613,y:253}],
    ["scene-bow-cycle","bow_forearm","bow_grip",{x:642.18,y:269.35}],
    ["scene-bow-cycle","bow_grip","bow",{x:669,y:263}],
    ["scene-bow-cycle","torso_jacket","violin_upper_arm",{x:792.98,y:166.86}],
    ["scene-bow-cycle","violin_upper_arm","violin_forearm",{x:815,y:218}],
    ["scene-bow-cycle","violin_forearm","violin_grip",{x:844,y:216}],
    ["scene-bow-cycle","violin_grip","violin_body",{x:844,y:216}],
    ["scene-hip-sway","torso_jacket","pelvis",{x:676,y:420}],
    ["scene-hip-sway","pelvis","left_thigh",{x:635,y:424}],
    ["scene-hip-sway","left_thigh","left_shin",{x:635,y:580}],
    ["scene-hip-sway","pelvis","right_thigh",{x:747,y:424}],
    ["scene-hip-sway","right_thigh","right_shin",{x:747,y:580}]
  ];
  for(const [scene,parent,child,anchor] of jointChecks){
    assertJointContinuity(tracks,scene,parent,child,anchor);
  }
});

test("performance hierarchy rejects parent cycles", () => {
  const character=makeCharacter();
  character.performance_hierarchy.nodes.find(n=>n.id==="torso_jacket").parent="bow";
  assert.throws(
    ()=>compileMotionTracks(projectFor(character),{fps:25}),
    /parent cycle/
  );
});

test("performance hierarchy rejects missing parent layers", () => {
  const character=makeCharacter();
  character.performance_hierarchy.nodes.find(n=>n.id==="bow").parent="missing";
  assert.throws(
    ()=>compileMotionTracks(projectFor(character),{fps:25}),
    /missing parent/
  );
});

test("characters without the opt-in performance hierarchy retain existing behavior", () => {
  const character=makeCharacter();
  delete character.performance_hierarchy;
  character.gestures={};
  character.scene_actions={};
  const tracks=compileMotionTracks(projectFor(character),{fps:25});
  assert.equal(tracks.filter(t=>t.property==="transform" && t.target.includes("-part-")).length,0);
});
