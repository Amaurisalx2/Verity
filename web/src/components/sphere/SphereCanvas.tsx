import { useEffect, useMemo, useRef, useState } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import { AGENT_ORDER, AGENTS, type AgentKey, type SphereState } from "@/state/investigation";
import {
  AGENT_LEVEL, FrameWindow, NUM_BANDS, PARTICLE_LEVELS, PULSE_LIFE_S, PULSE_SLOTS, QUALITY, REDUCED_MOTION_LEVEL, REDUCED_TAU_S,
  TRANSITION_TAU_S, buildParticleData, decideQuality, frameloopFor, glowEnvelope, hexToRgb, isNetworkState, newAudioSmooth, newQuality,
  nodePosition, nodePresenceTarget, NETWORK_SPHERE_RADIUS, pointMetrics, pulseSlot, smoothAudio, statusPulses, stepParams, targetParams,
  type AgentPulse, type SphereAgent, type SphereParams,
} from "./params";
import { CORE_FRAG, CORE_VERT, FIELD_FRAG, FIELD_VERT, NODE_FRAG, NODE_VERT, SPOKE_FRAG, SPOKE_VERT } from "./shaders";

export interface SphereCanvasProps {
  state: SphereState;
  audioLevel?: number;
  audioBands?: number[];
  agents?: SphereAgent[];
  reducedMotion: boolean;
  visible: boolean;
  onContextLost: () => void;
  onContextRestored: () => void;
  className?: string;
}

const CAM_DIST = 4.3;
const SPOKE_SEGMENTS = 14;
const N_AGENTS = AGENT_ORDER.length;
const TMP_Q = new THREE.Quaternion();
const TMP_V = new THREE.Vector3();

const additive = (): Partial<THREE.ShaderMaterialParameters> => ({
  transparent: true,
  depthTest: false,
  depthWrite: false,
  blending: THREE.CustomBlending,
  blendEquation: THREE.AddEquation,
  blendSrc: THREE.OneFactor,
  blendDst: THREE.OneFactor,
  blendSrcAlpha: THREE.OneFactor,
  blendDstAlpha: THREE.OneFactor,
});

/** Everything the GPU owns for one sphere. Built once, disposed on unmount. */
function createField() {
  const max = PARTICLE_LEVELS[0];
  const data = buildParticleData(max);

  const fieldGeo = new THREE.BufferGeometry();
  fieldGeo.setAttribute("position", new THREE.BufferAttribute(data.dir, 3));
  fieldGeo.setAttribute("aSeed", new THREE.BufferAttribute(data.seed, 4));
  fieldGeo.setDrawRange(0, max);

  const field: Record<string, THREE.IUniform> = {
    uNoiseT: { value: 0 }, uFlow: { value: 0 }, uRipplePhase: { value: 0 }, uPx: { value: 2 }, uCamDist: { value: CAM_DIST },
    uCompress: { value: 1 }, uInflow: { value: 0 }, uStructure: { value: 0 }, uNoiseAmp: { value: 0.07 }, uJitter: { value: 0.01 },
    uEnergy: { value: 0 }, uWave: { value: 0 }, uAudio: { value: 0 }, uLevel: { value: 0 }, uBreath: { value: 1 },
    uRippleGain: { value: 1 }, uDeform: { value: 1 }, uGlow: { value: 0 }, uBright: { value: 1 }, uSat: { value: 1 },
    uAlpha: { value: 1 }, uTint: { value: new THREE.Color(0.4, 0.66, 1) }, uBands: { value: new Float32Array(NUM_BANDS) },
    uPulse: { value: Array.from({ length: PULSE_SLOTS }, () => new THREE.Vector4(0, 1, 0, -1)) },
    uPulseCol: { value: Array.from({ length: PULSE_SLOTS }, () => new THREE.Vector3(1, 1, 1)) },
    uPulseAmp: { value: new Float32Array(PULSE_SLOTS) },
  };
  const fieldMat = new THREE.ShaderMaterial({ vertexShader: FIELD_VERT, fragmentShader: FIELD_FRAG, uniforms: field, ...additive() });
  const points = new THREE.Points(fieldGeo, fieldMat);
  points.frustumCulled = false;

  // agent nodes
  const nodePos = new Float32Array(N_AGENTS * 3);
  const nodeCol = new Float32Array(N_AGENTS * 3);
  const nodeIdx = new Float32Array(N_AGENTS);
  AGENT_ORDER.forEach((key, i) => {
    const d = nodePosition(key);
    const c = hexToRgb(AGENTS[key].accent);
    for (let k = 0; k < 3; k++) { nodePos[i * 3 + k] = d[k]; nodeCol[i * 3 + k] = c[k]; }
    nodeIdx[i] = i;
  });
  const nodeGeo = new THREE.BufferGeometry();
  nodeGeo.setAttribute("position", new THREE.BufferAttribute(nodePos, 3));
  nodeGeo.setAttribute("aColor", new THREE.BufferAttribute(nodeCol, 3));
  nodeGeo.setAttribute("aIdx", new THREE.BufferAttribute(nodeIdx, 1));
  const level = { value: new Float32Array(N_AGENTS) };
  const nodeU: Record<string, THREE.IUniform> = { uPx: { value: 2 }, uCamDist: { value: CAM_DIST }, uLevel: level };
  const nodeMat = new THREE.ShaderMaterial({ vertexShader: NODE_VERT, fragmentShader: NODE_FRAG, uniforms: nodeU, ...additive() });
  const nodes = new THREE.Points(nodeGeo, nodeMat);
  nodes.frustumCulled = false;

  // spokes: a line from the sphere's skin to each node, cut into segments so a packet can travel along it
  const verts = N_AGENTS * SPOKE_SEGMENTS * 2;
  const sPos = new Float32Array(verts * 3);
  const sSurf = new Float32Array(verts * 3);
  const sCol = new Float32Array(verts * 3);
  const sT = new Float32Array(verts);
  const sIdx = new Float32Array(verts);
  let v = 0;
  AGENT_ORDER.forEach((key, i) => {
    const d = nodePosition(key);
    const len = Math.hypot(d[0], d[1], d[2]);
    const c = hexToRgb(AGENTS[key].accent);
    for (let s = 0; s < SPOKE_SEGMENTS; s++) {
      for (let e = 0; e < 2; e++) {
        for (let k = 0; k < 3; k++) {
          sPos[v * 3 + k] = d[k];
          sSurf[v * 3 + k] = (d[k] / len) * NETWORK_SPHERE_RADIUS;
          sCol[v * 3 + k] = c[k] * 0.8 + 0.2;
        }
        sT[v] = (s + e) / SPOKE_SEGMENTS;
        sIdx[v] = i;
        v++;
      }
    }
  });
  const spokeGeo = new THREE.BufferGeometry();
  spokeGeo.setAttribute("position", new THREE.BufferAttribute(sPos, 3));
  spokeGeo.setAttribute("aSurf", new THREE.BufferAttribute(sSurf, 3));
  spokeGeo.setAttribute("aColor", new THREE.BufferAttribute(sCol, 3));
  spokeGeo.setAttribute("aT", new THREE.BufferAttribute(sT, 1));
  spokeGeo.setAttribute("aIdx", new THREE.BufferAttribute(sIdx, 1));
  const work = { value: new Float32Array(N_AGENTS) };
  const spokeU: Record<string, THREE.IUniform> = { uSpokeT: { value: 0 }, uLevel: level, uWork: work };
  const spokeMat = new THREE.ShaderMaterial({ vertexShader: SPOKE_VERT, fragmentShader: SPOKE_FRAG, uniforms: spokeU, ...additive() });
  const spokes = new THREE.LineSegments(spokeGeo, spokeMat);
  spokes.frustumCulled = false;

  const coreGeo = new THREE.BufferGeometry();
  coreGeo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(3), 3));
  const coreU: Record<string, THREE.IUniform> = { uSize: { value: 400 }, uTint: field.uTint, uIntensity: { value: 0.1 } };
  const coreMat = new THREE.ShaderMaterial({ vertexShader: CORE_VERT, fragmentShader: CORE_FRAG, uniforms: coreU, ...additive() });
  const core = new THREE.Points(coreGeo, coreMat);
  core.frustumCulled = false;

  // only the particles turn; nodes, spokes and glow stay put so the network reads as a stable arrangement
  const sphere = new THREE.Group();
  sphere.add(points);
  const group = new THREE.Group();
  group.add(spokes, core, sphere, nodes);

  return {
    group, sphere, field, nodeU, spokeU, coreU, fieldGeo,
    level: level.value, work: work.value,
    dispose() {
      for (const g of [fieldGeo, nodeGeo, spokeGeo, coreGeo]) g.dispose();
      for (const m of [fieldMat, nodeMat, spokeMat, coreMat]) m.dispose();
    },
  };
}

/** Mutable animation state that must survive between frames without re-rendering React. */
function createRuntime(state: SphereState, reduced: boolean) {
  return {
    params: targetParams(state, reduced),
    prevState: null as SphereState | null,
    prevReduced: reduced,
    netActive: false,
    time: 0,
    nodesEnter: 0,
    audio: newAudioSmooth(),
    acc: { rot: 0.6, noise: 0, flow: 0, ripple: 0, spoke: 0 },
    glowAge: -1,
    pulseAges: new Array<number>(PULSE_SLOTS).fill(-1),
    pulseWorld: Array.from({ length: PULSE_SLOTS }, () => new THREE.Vector3(0, 1, 0)),
    presence: new Float32Array(N_AGENTS),
    agentLevel: new Float32Array(N_AGENTS),
    agentWork: new Float32Array(N_AGENTS),
    quality: newQuality(reduced ? REDUCED_MOTION_LEVEL : 0),
    window: new FrameWindow(QUALITY),
    drawn: -1,
  };
}

interface SceneProps {
  state: SphereState;
  audioLevel: number;
  audioBands?: number[];
  agents: SphereAgent[];
  reducedMotion: boolean;
}

function Scene(props: SceneProps) {
  const { gl, invalidate } = useThree();
  const propsRef = useRef(props);
  propsRef.current = props;

  const field = useMemo(createField, []);
  useEffect(() => () => field.dispose(), [field]);
  const [r] = useState(() => createRuntime(props.state, props.reducedMotion));
  const pending = useRef<AgentPulse[]>([]);
  const lastStatus = useRef<Partial<Record<AgentKey, SphereAgent["status"]>>>({});

  // an agent's reported status change sends a wave from its node
  useEffect(() => {
    if (isNetworkState(props.state) && !props.reducedMotion) pending.current.push(...statusPulses(lastStatus.current, props.agents));
    const next: Partial<Record<AgentKey, SphereAgent["status"]>> = {};
    for (const a of props.agents) next[a.key] = a.status;
    lastStatus.current = next;
  }, [props.agents, props.state, props.reducedMotion]);

  useEffect(() => { invalidate(); }, [props.state, props.audioLevel, props.audioBands, props.agents, props.reducedMotion, invalidate]);

  useFrame((st, delta) => {
    const p = propsRef.current;
    const reduced = p.reducedMotion;
    const dt = Math.min(delta, 0.1);
    // own clock: R3F zeroes its clock whenever the frame loop mode changes (hidden, reduced motion)
    r.time += dt;
    const now = r.time;

    // lifecycle edges
    if (p.state !== r.prevState) {
      if (r.prevState !== null && p.state === "complete") r.glowAge = 0;
      r.prevState = p.state;
    }
    const net = isNetworkState(p.state);
    if (net && !r.netActive) r.nodesEnter = now;
    r.netActive = net;
    if (reduced !== r.prevReduced) {
      r.prevReduced = reduced;
      r.quality = newQuality(reduced ? REDUCED_MOTION_LEVEL : 0);
      r.window.reset();
    }

    // ease every parameter toward the state's target
    let busy = stepParams(r.params, targetParams(p.state, reduced), dt, reduced ? REDUCED_TAU_S : TRANSITION_TAU_S);
    const prm: SphereParams = r.params;

    smoothAudio(r.audio, p.state === "listening" ? p.audioLevel : 0, p.state === "listening" ? p.audioBands : undefined, dt);
    const audioLive = r.audio.level + r.audio.bands.reduce((a, b) => a + b, 0);

    // accumulators, so a changing speed never makes a phase jump
    const a = r.acc;
    a.rot += dt * prm.rotSpeed;
    a.noise += dt * prm.noiseSpeed;
    a.flow += dt * prm.flowSpeed;
    a.ripple += dt * (prm.waveSpeed + r.audio.level * 3.2 * prm.audio);
    a.spoke += dt;

    if (r.glowAge >= 0) {
      r.glowAge += dt * (reduced ? 0.4 : 1);
      if (r.glowAge > 6) r.glowAge = -1;
    }
    const glow = glowEnvelope(r.glowAge);

    // events -> waves
    for (let i = 0; i < PULSE_SLOTS; i++) {
      if (r.pulseAges[i] >= 0) {
        r.pulseAges[i] += dt;
        if (r.pulseAges[i] > PULSE_LIFE_S) r.pulseAges[i] = -1;
      }
    }
    const U = field.field;
    const pulses = U.uPulse.value as THREE.Vector4[];
    const pulseCols = U.uPulseCol.value as THREE.Vector3[];
    const pulseAmp = U.uPulseAmp.value as Float32Array;
    const pulseWorld = r.pulseWorld;
    while (pending.current.length) {
      const ev = pending.current.shift()!;
      const slot = pulseSlot(r.pulseAges);
      const d = nodePosition(ev.key);
      const c = hexToRgb(AGENTS[ev.key].accent);
      pulseWorld[slot].set(d[0], d[1], d[2]).normalize();
      pulseCols[slot].set(c[0], c[1], c[2]);
      pulseAmp[slot] = ev.amp;
      r.pulseAges[slot] = 0;
    }
    // the shader works in the particles' own (turning) space
    field.sphere.rotation.set(0.3 + 0.04 * Math.sin(a.rot * 0.7), a.rot, 0.05);
    TMP_Q.copy(field.sphere.quaternion).invert();
    for (let i = 0; i < PULSE_SLOTS; i++) {
      TMP_V.copy(pulseWorld[i]).applyQuaternion(TMP_Q);
      pulses[i].set(TMP_V.x, TMP_V.y, TMP_V.z, r.pulseAges[i]);
    }

    // agent nodes: presence follows the state, brightness follows each agent's reported status
    const statusOf = new Map(p.agents.map((x) => [x.key, x.status]));
    const sinceEnter = now - r.nodesEnter;
    let nodeBusy = 0;
    const kEase = 1 - Math.exp(-dt / 0.3);
    AGENT_ORDER.forEach((key, i) => {
      const status = statusOf.get(key);
      const present = nodePresenceTarget(net && status !== undefined, sinceEnter, reduced ? 0 : i);
      const levelT = status ? AGENT_LEVEL[status] : 0;
      const workT = status === "working" ? 1 : 0;
      r.presence[i] += (present - r.presence[i]) * kEase;
      r.agentLevel[i] += (levelT - r.agentLevel[i]) * kEase;
      r.agentWork[i] += (workT - r.agentWork[i]) * kEase;
      nodeBusy = Math.max(nodeBusy, Math.abs(present - r.presence[i]), Math.abs(levelT - r.agentLevel[i]));
      const pulse = reduced ? 0 : 0.22 * Math.sin(now * 4 + i * 1.3) * r.agentWork[i];
      field.level[i] = r.presence[i] * prm.nodes * Math.max(0, r.agentLevel[i] + pulse);
      field.work[i] = reduced ? 0 : r.agentWork[i];
    });
    busy = Math.max(busy, nodeBusy);

    // uniforms
    const { size } = st;
    const dpr = st.viewport.dpr;
    const metrics = pointMetrics(size.height, dpr);
    U.uNoiseT.value = a.noise;
    U.uFlow.value = a.flow;
    U.uRipplePhase.value = a.ripple;
    U.uPx.value = metrics.px;
    U.uAlpha.value = metrics.alpha;
    U.uCompress.value = prm.compress;
    U.uInflow.value = prm.inflow;
    U.uStructure.value = prm.structure;
    U.uNoiseAmp.value = prm.noiseAmp;
    U.uJitter.value = prm.jitter;
    U.uEnergy.value = prm.energy;
    U.uWave.value = prm.wave;
    U.uAudio.value = prm.audio;
    U.uLevel.value = r.audio.level;
    U.uBreath.value = prm.breath;
    U.uRippleGain.value = prm.ripple;
    U.uDeform.value = prm.deform;
    U.uGlow.value = glow;
    U.uBright.value = prm.brightness;
    U.uSat.value = prm.saturation;
    (U.uTint.value as THREE.Color).setRGB(prm.tintR, prm.tintG, prm.tintB);
    (U.uBands.value as Float32Array).set(r.audio.bands);
    field.nodeU.uPx.value = Math.min(2.4, Math.max(0.9, size.height / 300)) * dpr;
    field.spokeU.uSpokeT.value = a.spoke;
    // the core sprite is world-aligned, so it does not turn with the sphere; it breathes with the compression only
    field.coreU.uSize.value = Math.min(900, size.height * dpr * 0.62 * prm.compress);
    field.coreU.uIntensity.value = (0.1 * prm.brightness + glow * 0.16 + r.audio.level * prm.audio * 0.1) * prm.saturation;

    // adaptive particle count (only meaningful while frames come at the display's pace)
    if (!reduced) {
      const mean = r.window.add(delta * 1000);
      if (mean !== null) {
        const next = decideQuality(r.quality, mean);
        if (next.level !== r.quality.level) r.window.reset();
        r.quality = next;
      }
    }
    const count = PARTICLE_LEVELS[r.quality.level];
    if (count !== r.drawn) {
      r.drawn = count;
      field.fieldGeo.setDrawRange(0, count);
      gl.domElement.dataset.particles = String(count);
      gl.domElement.dataset.quality = String(r.quality.level);
    }

    // reduced motion renders on demand: keep asking only while something is still changing
    if (reduced && (busy > 0.002 || r.glowAge >= 0 || audioLive > 0.004 || pending.current.length > 0)) invalidate();
  });

  return <primitive object={field.group} />;
}

export default function SphereCanvas({ state, audioLevel = 0, audioBands, agents = [], reducedMotion, visible, onContextLost, onContextRestored, className }: SphereCanvasProps) {
  const latest = useRef<HTMLCanvasElement | null>(null);
  return (
    <Canvas
      className={className}
      style={{ pointerEvents: "none" }}
      frameloop={frameloopFor(visible, reducedMotion)}
      dpr={[1, 1.75]}
      flat
      camera={{ position: [0, 0, CAM_DIST], fov: 38, near: 0.5, far: 12 }}
      gl={{ antialias: false, alpha: true, premultipliedAlpha: true, powerPreference: "high-performance", stencil: false, depth: false }}
      onCreated={({ gl }) => {
        gl.setClearColor(0x000000, 0);
        latest.current = gl.domElement;
        // an unmounting canvas (and React StrictMode's first mount) is deliberately lost; only the live one counts
        const live = () => gl.domElement.isConnected && latest.current === gl.domElement;
        // preventDefault lets the browser restore the context; three.js re-uploads everything when it does
        gl.domElement.addEventListener("webglcontextlost", (e) => { e.preventDefault(); if (live()) onContextLost(); });
        gl.domElement.addEventListener("webglcontextrestored", () => { if (live()) onContextRestored(); });
      }}
    >
      <Scene state={state} audioLevel={audioLevel} audioBands={audioBands} agents={agents} reducedMotion={reducedMotion} />
    </Canvas>
  );
}
