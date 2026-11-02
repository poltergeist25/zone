// The live demo is available on any browser with the required camera features.
export function demoAvailability(env) {
  if (!env.secure || !env.camera || !env.worker || !env.canvas || !env.bitmap) return 'unsupported';
  return 'available';
}
