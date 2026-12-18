import { useMemo, useState } from 'react'
import { inr } from '../api/client'
import type { GraphEdge, GraphNode } from '../api/types'

const W = 760
const H = 520
const CX = W / 2
const CY = H / 2

type Placed = GraphNode & { x: number; y: number; r: number }

/** Radial money-flow graph: the merchant in the centre, suspicious loop handles on the inner ring and normal counterparties outside. */
export default function FraudGraphCanvas({ nodes, edges }: { nodes: GraphNode[]; edges: GraphEdge[] }) {
  const [hoverEdge, setHoverEdge] = useState<number | null>(null)
  const [hoverNode, setHoverNode] = useState<string | null>(null)

  const placed = useMemo(() => {
    const maxVol = Math.max(1, ...nodes.map((n) => n.volume))
    const radius = (n: GraphNode) => (n.role === 'merchant' ? 26 : 7 + 14 * Math.sqrt(n.volume / maxVol))
    const inner = nodes.filter((n) => n.role === 'loop_counterparty')
    const outer = nodes.filter((n) => n.role !== 'loop_counterparty' && n.role !== 'merchant')
      .sort((a, b) => (a.role === b.role ? b.volume - a.volume : a.role === 'supplier' ? -1 : 1))
    const map = new Map<string, Placed>()
    nodes.filter((n) => n.role === 'merchant').forEach((n) => map.set(n.id, { ...n, x: CX, y: CY, r: radius(n) }))
    inner.forEach((n, i) => {
      const a = (i / inner.length) * Math.PI * 2 - Math.PI / 2
      map.set(n.id, { ...n, x: CX + 135 * Math.cos(a), y: CY + 135 * Math.sin(a), r: radius(n) })
    })
    outer.forEach((n, i) => {
      const a = (i / outer.length) * Math.PI * 2 - Math.PI / 2 + 0.2
      map.set(n.id, { ...n, x: CX + 330 * Math.cos(a), y: CY + 215 * Math.sin(a), r: radius(n) })
    })
    return map
  }, [nodes])

  const maxAmt = Math.max(1, ...edges.map((e) => e.amount))
  const drawn = edges
    .map((e, i) => ({ e, i, s: placed.get(e.source), t: placed.get(e.target) }))
    .filter((d): d is { e: GraphEdge; i: number; s: Placed; t: Placed } => !!d.s && !!d.t)
    .sort((a, b) => Number(a.e.is_suspicious) - Number(b.e.is_suspicious)) // red edges on top

  const path = (s: Placed, t: Placed) => {
    const dx = t.x - s.x, dy = t.y - s.y
    const len = Math.hypot(dx, dy) || 1
    // curve to one side, so A→B and B→A stay visible as separate arcs
    const mx = (s.x + t.x) / 2 - (dy / len) * 26
    const my = (s.y + t.y) / 2 + (dx / len) * 26
    // stop at the target's rim, so the arrowhead stays visible
    const ex = t.x - ((t.x - mx) / Math.hypot(t.x - mx, t.y - my)) * (t.r + 3)
    const ey = t.y - ((t.y - my) / Math.hypot(t.x - mx, t.y - my)) * (t.r + 3)
    return { d: `M ${s.x} ${s.y} Q ${mx} ${my} ${ex} ${ey}`, mx, my }
  }

  const color = (n: Placed) => (n.role === 'merchant' ? (n.is_suspicious ? '#EF4444' : '#002970')
    : n.is_suspicious ? '#EF4444' : n.role === 'supplier' ? '#F59E0B' : '#00BAF2')

  const he = hoverEdge !== null ? edges[hoverEdge] : null
  const hn = hoverNode ? placed.get(hoverNode) : null

  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full rounded-xl bg-[radial-gradient(circle_at_center,#F8FBFF,#EEF3FA)]">
        <defs>
          <marker id="arr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M0,0 L10,5 L0,10 z" fill="#94A3B8" />
          </marker>
          <marker id="arr-red" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M0,0 L10,5 L0,10 z" fill="#EF4444" />
          </marker>
          <filter id="red-glow" x="-50%" y="-50%" width="200%" height="200%">
            <feGaussianBlur stdDeviation="3.5" result="b" />
            <feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge>
          </filter>
        </defs>

        {drawn.map(({ e, i, s, t }) => {
          const { d } = path(s, t)
          const w = 1 + 5 * Math.sqrt(e.amount / maxAmt)
          const active = hoverEdge === i || hoverNode === e.source || hoverNode === e.target
          return (
            <g key={i} onMouseEnter={() => setHoverEdge(i)} onMouseLeave={() => setHoverEdge(null)} className="cursor-pointer">
              {e.is_suspicious && <path d={d} stroke="#EF4444" strokeWidth={w + 5} fill="none" opacity={0.25} className="edge-glow" filter="url(#red-glow)" />}
              <path d={d} fill="none"
                stroke={e.is_suspicious ? '#EF4444' : active ? '#002970' : '#CBD5E1'}
                strokeWidth={active ? w + 1.5 : w}
                strokeDasharray={e.is_suspicious ? undefined : '0'}
                markerEnd={e.is_suspicious ? 'url(#arr-red)' : 'url(#arr)'}
                opacity={hoverNode && !active ? 0.25 : 1} />
              <path d={d} stroke="transparent" strokeWidth={14} fill="none" />
            </g>
          )
        })}

        {[...placed.values()].map((n) => (
          <g key={n.id} transform={`translate(${n.x},${n.y})`} onMouseEnter={() => setHoverNode(n.id)} onMouseLeave={() => setHoverNode(null)} className="cursor-pointer">
            {n.is_suspicious && <circle r={n.r + 7} fill="#EF4444" opacity={0.18} className="edge-glow" />}
            <circle r={n.r} fill={color(n)} stroke="white" strokeWidth={2.5} />
            {n.role === 'merchant' && <text y={4} textAnchor="middle" fontSize={10} fontWeight={700} fill="white">SBX</text>}
            <text y={n.r + 13} textAnchor="middle" fontSize={10} fontWeight={n.is_suspicious ? 700 : 500}
              fill={n.is_suspicious ? '#B91C1C' : '#475569'}>{n.label}</text>
          </g>
        ))}
      </svg>

      {(he || hn) && (
        <div className="pointer-events-none absolute left-3 top-3 max-w-xs rounded-xl bg-navy/95 px-3 py-2 text-xs text-white shadow-xl">
          {he && (
            <>
              <div className="font-semibold">{placed.get(he.source)?.label} → {placed.get(he.target)?.label}</div>
              <div className="num mt-0.5">{inr(he.amount)} across {he.count} txns</div>
              <div>Round-figure share: {(he.round_ratio * 100).toFixed(0)}%</div>
              {he.is_suspicious && <div className="mt-1 font-semibold text-red-300">⚠ Part of a closed circular-trading loop</div>}
            </>
          )}
          {!he && hn && (
            <>
              <div className="font-semibold">{hn.label}</div>
              <div className="capitalize">{hn.role}{hn.is_suspicious ? ' · suspicious' : ''}</div>
              <div className="num">Flow volume {inr(hn.volume)}</div>
            </>
          )}
        </div>
      )}

      <div className="mt-2 flex flex-wrap gap-4 text-[11px] text-slate-500">
        <Legend c="#002970" t="Merchant (Soundbox)" />
        <Legend c="#00BAF2" t="Customer payer" />
        <Legend c="#F59E0B" t="Supplier (outflow)" />
        <Legend c="#EF4444" t="Loop counterparty (unverified)" />
        <span>Edge width = ₹ volume · hover for details</span>
      </div>
    </div>
  )
}

const Legend = ({ c, t }: { c: string; t: string }) => (
  <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full" style={{ background: c }} />{t}</span>
)
