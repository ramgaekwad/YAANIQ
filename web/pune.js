// The fixed URL is the only request. Search terms, device positions and
// tentative host pins stay in the browser. See data/README.md for the format.
let puneDownload
function loadPune() {
  if (!puneDownload) {
    puneDownload = fetch('/data/pune.json.gz').then(async response => {
      if (!response.ok) throw Error('Pune data unavailable')
      const body = response.headers.get('Content-Encoding') === 'gzip'
        ? response.body : response.body.pipeThrough(new DecompressionStream('gzip'))
      return createPuneIndex(await new Response(body).json())
    }).catch(error => {
      puneDownload = null
      throw error
    })
  }
  return puneDownload
}

// Local equirectangular approximation in metres over central Pune.
function puneMetres(a, b) {
  return Math.hypot((a[0] - b[0]) * 105430, (a[1] - b[1]) * 111195)
}

function createPuneIndex({bounds, coords, roads, names, rules, places, isolated}) {
  const [west,south,east,north] = bounds
  const covers = ([x,y]) => x >= west && x <= east && y >= south && y <= north
  const normalize = s => s.toLowerCase().replace(/[^\p{L}\p{M}\d]+/gu, ' ').replace(/\brd\b/g, 'road').trim()
  const entries = []
  function add(name, address, point) {
    entries.push({name, address, point, text:normalize(name + ' ' + address)})
  }
  for (const [name, address, x, y] of places) add(name, address, [x,y])
  const longest = new Map()
  for (const road of roads) {
    const id = road[0]
    if (id && road.length > (longest.get(id)?.length || 0)) longest.set(id,road)
  }
  for (const [id,road] of longest) add(names[id], 'Pune', coords[road[1 + Math.floor(road.length / 2)]])

  function suggest(value) {
    const text = normalize(value).replace(/ pune$/, '')
    if (text.length < 2) return []
    const words = text.split(' ')
    return entries.filter(p => words.every(word => p.text.includes(word)))
      .sort((a,b) => Number(b.text.startsWith(text)) - Number(a.text.startsWith(text)) ||
        a.text.length - b.text.length).slice(0,6)
  }

  function reverse(point) {
    if (!covers(point)) return ''
    let label = '', best = 350
    for (const [name, address, x, y] of places) {
      const d = puneMetres(point, [x,y])
      if (d < Math.min(best, 60)) {
        label = [name,address].filter(Boolean).join(', ')
        best = d
      }
    }
    if (label) return label
    // Project onto each named street segment, including long straight roads.
    for (const road of roads) {
      if (!road[0]) continue
      for (let i=3; i<road.length; i++) {
        const a = coords[road[i-1]], b = coords[road[i]]
        const x = (a[0]-point[0])*105430, y = (a[1]-point[1])*111195
        const dx = (b[0]-a[0])*105430, dy = (b[1]-a[1])*111195
        const t = Math.min(1, Math.max(0, -(x*dx+y*dy)/(dx*dx+dy*dy || 1)))
        const distance = Math.hypot(x+t*dx,y+t*dy)
        if (distance < best) { best = distance; label = names[road[0]] }
      }
    }
    return label
  }

  const excluded = new Set(isolated)
  function snap(point) {
    if (!covers(point)) return null
    let nearest = null, best = 600
    for (let i=0; i<coords.length; i++) {
      const d = puneMetres(coords[i], point)
      if (d < best && !excluded.has(i)) { best = d; nearest = i }
    }
    return nearest
  }

  // Lazy directed graph. Keep incoming way identity at restricted junctions.
  let graph
  const turns = new Map()
  for (const [node,from,to,only] of rules) {
    if (!turns.has(node)) turns.set(node, [])
    turns.get(node).push({from,to,only})
  }
  function buildGraph() {
    graph = coords.map(() => [])
    roads.forEach((road, way) => {
      for (let i=3; i<road.length; i++) {
        const a = road[i-1], b = road[i]
        const metres = puneMetres(coords[a],coords[b])
        const seconds = metres * 3.6 / Math.abs(road[1])
        graph[a].push({node:b, way, seconds, metres})
        if (road[1] > 0) graph[b].push({node:a, way, seconds, metres})
      }
    })
  }

  function route(start, end) {
    const source = snap(start), target = snap(end)
    if (source === null || target === null) return null
    if (!graph) buildGraph()
    const queue = new RouteQueue()
    const visited = new Set()
    queue.add({node:source, way:-1, seconds:0, priority:0})
    while (queue.length) {
      const step = queue.pop()
      if (step.node === target) return describe(step)
      const restrictions = turns.get(step.node)
      const key = restrictions ? step.node + '/' + step.way : step.node
      if (visited.has(key)) continue
      visited.add(key)
      for (const edge of graph[step.node]) {
        if (edge.node === step.prev?.node) continue
        if (restrictions?.some(r => r.from === step.way && (r.only ? r.to !== edge.way : r.to === edge.way))) continue
        const seconds = step.seconds + edge.seconds
        // A* lower bound using the highest speed in the demo model (45 km/h).
        const priority = seconds + puneMetres(coords[edge.node], coords[target]) * 3.6 / 45
        queue.add({...edge, seconds, priority, prev:step})
      }
    }
    return null
  }

  function describe(last) {
    const path = [], legs = []
    let metres = 0
    for (let s=last; s; s=s.prev) {
      path.push(coords[s.node])
      if (!s.prev) break
      metres += s.metres
      const name = names[roads[s.way][0]] || 'Local road'
      if (legs.at(-1)?.name !== name) legs.push({name, metres:0, path:[coords[s.node]]})
      legs.at(-1).metres += s.metres
      legs.at(-1).path.push(coords[s.prev.node])
    }
    for (const leg of legs) leg.path.reverse()
    return {path:path.reverse(), legs:legs.reverse(), metres, seconds:last.seconds}
  }
  return {suggest, reverse, route, covers}
}

class RouteQueue {
  heap = []
  get length() { return this.heap.length }
  add(value) {
    const heap = this.heap
    let i = heap.length
    while (i > 0) {
      const parent = (i-1) >> 1
      if (heap[parent].priority <= value.priority) break
      heap[i] = heap[parent]
      i = parent
    }
    heap[i] = value
  }
  pop() {
    const heap = this.heap, first = heap[0], last = heap.pop()
    if (heap.length) {
      let i = 0
      while (2*i+1 < heap.length) {
        let child = 2*i+1
        if (heap[child+1]?.priority < heap[child].priority) child++
        if (heap[child].priority >= last.priority) break
        heap[i] = heap[child]
        i = child
      }
      heap[i] = last
    }
    return first
  }
}
