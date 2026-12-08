/**
 * Line colours that tell routes apart on the map. They are deliberately unlike the risk colours (green to
 * dark red), which belong to checkpoint markers: a blue line must never be mistaken for a risk level.
 */
export const ROUTE_COLORS = ['#1565c0', '#6a1b9a', '#00838f', '#5d4037', '#455a64'] as const

export function routeColor(index: number): string {
  const color = ROUTE_COLORS[index % ROUTE_COLORS.length]
  return color ?? '#1565c0'
}
