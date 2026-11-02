// Same face-height geometry as native LandmarkHeightCalibration; no identity data.
export const YELLOW = .45, RED = .85;
export function validFace(p) {
  return p && ['eyes','nose','chin','x','width'].every(k => Number.isFinite(p[k])) &&
    p.eyes >= 0 && p.chin <= 1 && p.nose-p.eyes > .003 && p.chin > p.nose && p.width > .06;
}
export function calibrate(samples) {
  if (samples.length < 12 || !samples.every(validFace)) return null;
  const p = Object.fromEntries(['eyes','nose','chin','x','width'].map(k => [k,samples.reduce((s,p)=>s+p[k],0)/samples.length]));
  if (Math.max(...samples.map(s=>s.nose))-Math.min(...samples.map(s=>s.nose)) > (p.chin-p.eyes)*.18) return null;
  return {...p,line:p.nose+(p.chin-p.nose)/3};
}
export function measure(base,p) {
  if (!base || !validFace(p)) return null;
  const position=(p.nose-base.line)/(p.nose-p.eyes);
  const neutral=(base.nose-base.line)/(base.nose-base.eyes);
  const d=Math.max(0,position<0 ? YELLOW*Math.max(0,(position-neutral)/-neutral) : YELLOW+position*(RED-YELLOW));
  const zone=d>=RED?'red':d>=YELLOW?'yellow':'green';
  const score=d<YELLOW ? 100-15*d/YELLOW : d<RED ? 85-35*(d-YELLOW)/(RED-YELLOW) : Math.max(0,50-50*(d-RED)/RED);
  return {d,zone,score};
}
export function chooseFace(faces, previous, base) {
  const valid=faces.filter(validFace);
  if (!valid.length) return null;
  const target=previous || base;
  if (!target) return valid.reduce((a,b)=>a.width>b.width?a:b);
  const sorted=valid.map(p=>({p,cost:Math.abs(p.x-target.x)+Math.abs(p.nose-target.nose)*.6+Math.abs(Math.log(p.width/target.width))*.15})).sort((a,b)=>a.cost-b.cost);
  // Never jump to a distant second person. Reacquire around the calibrated seat.
  return sorted[0].cost<.3 ? sorted[0].p : null;
}
