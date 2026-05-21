<script setup>
import * as echarts from 'echarts'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { getEvidence, getNeighbors, getPath, getStats, searchEntity } from './api'

const apiBaseUrl = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
const apiBaseUrlLabel = import.meta.env.VITE_API_BASE_URL
  ? apiBaseUrl
  : `${apiBaseUrl}（仅当 8000 无法连接时尝试 http://localhost:8001）`

const activeTab = ref('overview')
const loading = ref(false)
const error = ref('')
const stats = ref(null)

const searchName = ref('变构飞行器')
const searchResults = ref([])
const selectedEntity = ref('')
const entityGraph = ref({ nodes: [], links: [] })
const pathGraph = ref({ nodes: [], links: [] })
const overviewGraph = ref({ nodes: [], links: [] })
const overviewEntity = ref('变构飞行器')
const overviewNodeLimit = ref(60)
const overviewEdgeLimit = ref(120)

const pathEntity = ref('折叠构型')
const pathResult = ref(null)

const evidenceHead = ref('折叠构型')
const evidenceTail = ref('升阻比')
const evidenceRelation = ref('')
// 当为 true 时，即使用户在输入框里填了 evidenceRelation，也会不传 relation 参数
// 从而展示同一对 head/tail 的所有关系类型证据。
const ignoreRelationFilter = ref(false)
const evidences = ref([])

const entityChartEl = ref(null)
const pathChartEl = ref(null)
const overviewChartEl = ref(null)
let entityChart = null
let pathChart = null
let overviewChart = null

const entityTypesTop = computed(() => stats.value?.entity_type_distribution?.slice(0, 10) || [])
const relTypesTop = computed(() => stats.value?.relationship_type_distribution?.slice(0, 10) || [])
const keyMetricBars = computed(() => {
  const nodeCount = stats.value?.node_count || 0
  const relationshipCount = stats.value?.relationship_count || 0
  const entityTypeCount = stats.value?.entity_type_count ?? entityTypesTop.value.length
  const relationshipTypeCount = stats.value?.relationship_type_count ?? relTypesTop.value.length
  const evidenceCount = stats.value?.evidence_count ?? 0
  const evidenceCoverage = Number(((stats.value?.evidence_coverage ?? 0) * 100).toFixed(2))
  return [
    { key: '节点数', value: nodeCount },
    { key: '关系数', value: relationshipCount },
    { key: '实体类型数', value: entityTypeCount },
    { key: '关系类型数', value: relationshipTypeCount },
    { key: '证据覆盖率(%)', value: evidenceCoverage, unit: '%' },
    { key: '带证据关系数', value: evidenceCount },
  ]
})

const metricScale = computed(() => {
  const m = keyMetricBars.value
  const byKey = Object.fromEntries(m.map((x) => [x.key, Number(x.value || 0)]))
  const maxCount = Math.max(byKey['节点数'] || 0, byKey['关系数'] || 0, byKey['带证据关系数'] || 0, 1)
  const maxTypeCount = Math.max(byKey['实体类型数'] || 0, byKey['关系类型数'] || 0, 1)
  return { maxCount, maxTypeCount }
})

function formatApiDetail(data) {
  if (!data || data.detail == null) return ''
  const d = data.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d))
    return d.map((x) => (typeof x === 'object' && x?.msg ? x.msg : String(x))).join('；')
  return String(d)
}

function setError(e) {
  let msg =
    typeof e === 'string'
      ? e
      : formatApiDetail(e?.response?.data) || e?.message || String(e)
  if (msg === 'Network Error' && e?.response?.data)
    msg = formatApiDetail(e.response.data) || msg
  error.value = msg
}

function clearError() {
  error.value = ''
}

function toDisplayType(typeName = '') {
  return typeName
}

function typeColor(label) {
  const map = {
    // Neo4j 风格：灰黑底 + 柔和多色点缀
    AircraftScheme: '#8dd3c7',
    MorphingMode: '#80b1d3',
    AerodynamicLayout: '#bebada',
    StructuralPart: '#fdb462',
    MorphingMechanism: '#b3de69',
    ActuationMethod: '#fccde5',
    ControlMethod: '#fb8072',
    FlightCondition: '#ffffb3',
    PerformanceMetric: '#b15928',
    MissionScenario: '#ccebc5',
    ConstraintRisk: '#ffed6f',
    ValidationMethod: '#d9d9d9',
    Evidence: '#d9f0ff',
    Entity: '#9adbe8',
  }
  return map[label] || '#9adbe8'
}

function chipStyle(label) {
  const c = typeColor(label)
  return {
    background: `rgba(${parseInt(c.slice(1, 3), 16)}, ${parseInt(c.slice(3, 5), 16)}, ${parseInt(c.slice(5, 7), 16)}, 0.26)`,
    borderColor: `rgba(${parseInt(c.slice(1, 3), 16)}, ${parseInt(c.slice(3, 5), 16)}, ${parseInt(c.slice(5, 7), 16)}, 0.55)`,
    color: 'rgba(244,247,250,0.92)',
  }
}

function toRgb(c) {
  if (!c || typeof c !== 'string' || !c.startsWith('#') || c.length !== 7) return { r: 160, g: 170, b: 182 }
  return {
    r: parseInt(c.slice(1, 3), 16),
    g: parseInt(c.slice(3, 5), 16),
    b: parseInt(c.slice(5, 7), 16),
  }
}

function relColor(relType = '') {
  const palette = ['#ff6fb1', '#b19bff', '#7cf6ff', '#ffc56e', '#a8ffb5', '#ff8f7a', '#ffd5f0']
  const s = String(relType || '')
  let h = 0
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0
  return palette[h % palette.length]
}

function relAccentStyle(relType) {
  const c = relColor(relType)
  return {
    borderLeftColor: c,
    boxShadow: `0 0 0 1px rgba(255,255,255,0.06), 0 10px 22px rgba(0,0,0,0.22), 0 0 0 0 rgba(0,0,0,0)`,
  }
}

function relChipStyle(relType) {
  const c = relColor(relType)
  const rgb = toRgb(c)
  return {
    background: `rgba(${rgb.r},${rgb.g},${rgb.b},0.22)`,
    borderColor: `rgba(${rgb.r},${rgb.g},${rgb.b},0.55)`,
    color: 'rgba(244,247,250,0.92)',
  }
}

function confidenceColor(conf) {
  const v = Number(conf)
  if (!Number.isFinite(v)) return '#ffd5f0'
  // 高置信度：更“冷亮”；低置信度：更“暖亮”
  if (v >= 0.85) return '#7cf6ff'
  if (v >= 0.75) return '#a8ffb5'
  if (v >= 0.65) return '#b19bff'
  if (v >= 0.5) return '#ffc56e'
  return '#ff8f7a'
}

function confidenceAccentStyle(conf) {
  const c = confidenceColor(conf)
  const rgb = toRgb(c)
  return {
    borderLeftColor: c,
    boxShadow: `0 0 0 1px rgba(255,255,255,0.06), 0 10px 22px rgba(0,0,0,0.22), 0 0 0 0 rgba(0,0,0,0)`,
    outline: `1px solid rgba(${rgb.r},${rgb.g},${rgb.b},0.12)`,
  }
}

function normalizeGraphPayload(g) {
  const rawNodes = Array.isArray(g?.nodes) ? g.nodes : []
  const rawLinks = Array.isArray(g?.links) ? g.links : []
  const nodes = rawNodes
    .filter((n) => n && (n.id || n.properties?.node_id || n.properties?.name))
    .map((n) => {
      const labels = Array.isArray(n.labels) ? n.labels : []
      const primaryLabel = labels.find((x) => x && x !== 'Entity') || labels[0] || n.properties?.label || 'Entity'
      return {
        id: String(n.id || n.properties?.node_id || n.properties?.name),
        name: n.name || n.properties?.name || '未命名实体',
        labels: [primaryLabel],
      }
    })
  const idSet = new Set(nodes.map((n) => n.id))
  const links = rawLinks
    .filter((l) => l && l.source && l.target && idSet.has(String(l.source)) && idSet.has(String(l.target)))
    .map((l) => ({
      source: String(l.source),
      target: String(l.target),
      type: l.type || 'related_to',
      relation_type: l.relation_type || l.type || 'related_to',
      evidence_sentence: l.evidence_sentence ?? null,
      source_document: l.source_document ?? null,
      page: l.page ?? null,
      confidence: l.confidence ?? null,
      head_name: l.head_name ?? null,
      tail_name: l.tail_name ?? null,
    }))
  return { nodes, links }
}

function sliceGraph(graphData, nodeLimit, edgeLimit) {
  const nodes = graphData.nodes || []
  const links = graphData.links || []
  if (!nodes.length || !links.length) return { nodes, links }

  const limitedLinks = links.slice(0, Math.max(1, edgeLimit || 0))
  const usedIds = new Set()
  for (const l of limitedLinks) {
    usedIds.add(l.source)
    usedIds.add(l.target)
  }
  const filteredNodes = nodes.filter((n) => usedIds.has(n.id)).slice(0, Math.max(1, nodeLimit || 0))
  const idSet = new Set(filteredNodes.map((n) => n.id))
  const finalLinks = limitedLinks.filter((l) => idSet.has(l.source) && idSet.has(l.target))
  return { nodes: filteredNodes, links: finalLinks }
}

function buildGraphOption(graphData, title) {
  const nodes = graphData.nodes.map((n) => {
    const label = n.labels?.[0] || 'Entity'
    const c = typeColor(label)
    const rgb = toRgb(c)
    return {
      id: n.id,
      name: n.name,
      value: label,
      category: label,
      symbolSize: 20,
      itemStyle: {
        color: c,
        borderColor: `rgba(${rgb.r},${rgb.g},${rgb.b},0.55)`,
        borderWidth: 1,
        shadowBlur: 10,
        shadowColor: `rgba(${rgb.r},${rgb.g},${rgb.b},0.18)`,
      },
      label: { show: true, color: 'rgba(230,235,242,0.92)', fontSize: 11 },
    }
  })
  const links = graphData.links.map((l) => ({
    source: l.source,
    target: l.target,
    value: l.type,
    relation_type: l.relation_type || l.type,
    head_name: l.head_name || null,
    tail_name: l.tail_name || null,
    lineStyle: { color: 'rgba(176, 182, 193, 0.28)', width: 1.15, curveness: 0.04 },
  }))
  const categories = Array.from(new Set(nodes.map((n) => n.category))).map((c) => ({
    name: c,
    itemStyle: { color: typeColor(c) },
  }))
  return {
    backgroundColor: 'transparent',
    title: {
      text: title,
      left: 12,
      top: 10,
      textStyle: { color: 'rgba(230,235,242,0.92)', fontSize: 14, fontWeight: 600 },
    },
    tooltip: {
      trigger: 'item',
      formatter: (p) => {
        if (p.dataType === 'edge') return `关系类型：${p.data?.value || ''}`
        return `实体：${p.data?.name || ''}<br/>类型：${toDisplayType(p.data?.category || '')}`
      },
      backgroundColor: 'rgba(18,22,28,0.98)',
      borderColor: 'rgba(176,182,193,0.22)',
      textStyle: { color: 'rgba(230,235,242,0.92)' },
    },
    legend: [
      {
        data: categories.map((c) => c.name),
        textStyle: { color: 'rgba(196,202,212,0.86)' },
        left: 12,
        bottom: 8,
        type: 'scroll',
      },
    ],
    series: [
      {
        type: 'graph',
        layout: 'force',
        data: nodes,
        links,
        categories,
        roam: true,
        draggable: true,
        label: { position: 'right' },
        edgeSymbol: ['none', 'arrow'],
        edgeSymbolSize: [0, 6],
        emphasis: { focus: 'adjacency', lineStyle: { width: 2.2 } },
        force: { repulsion: 200, edgeLength: 85, gravity: 0.12 },
      },
    ],
  }
}

function initChart(target) {
  if (!target) return null
  return echarts.init(target, null, { renderer: 'canvas' })
}

function renderEntityChart() {
  if (!entityChartEl.value) return
  if (!entityChart) entityChart = initChart(entityChartEl.value)
  const g = normalizeGraphPayload(entityGraph.value)
  entityChart.setOption(buildGraphOption(g, selectedEntity.value ? `实体子图：${selectedEntity.value}` : '实体子图'), true)

  entityChart.off('click')
  entityChart.on('click', async (params) => {
    if (params?.dataType !== 'node') return
    const name = params?.data?.name
    if (!name) return
    pathEntity.value = String(name)
    activeTab.value = 'path'
    await nextTick()
    await runPath()
  })
}

function renderPathChart() {
  if (!pathChartEl.value) return
  if (!pathChart) pathChart = initChart(pathChartEl.value)
  const g = normalizeGraphPayload(pathGraph.value)
  pathChart.setOption(buildGraphOption(g, `关系子图：${pathEntity.value}`), true)

  pathChart.off('click')
  pathChart.on('click', async (params) => {
    if (params?.dataType !== 'edge') return
    const edge = params.data || {}
    const id2name = new Map(g.nodes.map((n) => [n.id, n.name]))
    const head = edge.head_name || id2name.get(String(edge.source))
    const tail = edge.tail_name || id2name.get(String(edge.target))
    const relation = edge.relation_type || edge.value
    if (!head || !tail || !relation) {
      error.value = '未能解析关系方向，无法打开证据详情。'
      return
    }
    await openEvidenceFromRelation({ head, tail, relation })
  })
}

function renderOverviewChart() {
  if (!overviewChartEl.value) return
  if (!overviewChart) overviewChart = initChart(overviewChartEl.value)
  const g0 = normalizeGraphPayload(overviewGraph.value)
  const g = sliceGraph(g0, Number(overviewNodeLimit.value), Number(overviewEdgeLimit.value))
  const option = buildGraphOption(g, `默认子图：${overviewEntity.value}`)
  overviewChart.setOption(option, true)

  overviewChart.off('click')
  overviewChart.on('click', async (params) => {
    if (params?.dataType === 'node') {
      const name = params?.data?.name
      if (!name) return
      searchName.value = name
      activeTab.value = 'entity'
      await nextTick()
      await doSearch()
      await loadNeighbors(name)
      return
    }
    if (params?.dataType === 'edge') {
      const sourceId = params?.data?.source
      const targetId = params?.data?.target
      const rel = params?.data?.relation_type || params?.data?.value
      const headFromPayload = params?.data?.head_name
      const tailFromPayload = params?.data?.tail_name
      const id2name = new Map(g.nodes.map((n) => [n.id, n.name]))
      const head = headFromPayload || id2name.get(String(sourceId))
      const tail = tailFromPayload || id2name.get(String(targetId))
      if (!head || !tail || !rel) {
        error.value = '未能解析边信息，暂时无法跳转证据页。'
        return
      }
      await openEvidenceFromRelation({ head, tail, relation: rel })
    }
  })
}

function resizeCharts() {
  entityChart?.resize()
  pathChart?.resize()
  overviewChart?.resize()
}

async function refreshStats() {
  loading.value = true
  clearError()
  try {
    stats.value = await getStats()
  } catch (e) {
    setError(e)
  } finally {
    loading.value = false
  }
}

async function doSearch() {
  loading.value = true
  clearError()
  try {
    searchResults.value = await searchEntity(searchName.value, 20)
  } catch (e) {
    setError(e)
  } finally {
    loading.value = false
  }
}

async function loadNeighbors(name, options = {}) {
  loading.value = true
  clearError()
  const { switchToEntityTab = true, target = 'entity' } = options
  selectedEntity.value = name
  try {
    const g = await getNeighbors(name, 120)
    const normalized = normalizeGraphPayload(g)
    if (target === 'overview') {
      overviewEntity.value = name
      overviewGraph.value = normalized
    } else {
      entityGraph.value = normalized
    }
    if (normalized.nodes.length === 0 || normalized.links.length === 0) {
      error.value = '子图结果为空：该实体暂无可视化邻居关系。'
    }
    await nextTick()
    if (switchToEntityTab && activeTab.value !== 'entity') {
      activeTab.value = 'entity'
      await nextTick()
    }
    if (target === 'overview') renderOverviewChart()
    else renderEntityChart()
  } catch (e) {
    setError(e)
  } finally {
    loading.value = false
  }
}

async function openEvidenceFromRelation({ head, tail, relation }) {
  evidenceHead.value = String(head)
  evidenceTail.value = String(tail)
  evidenceRelation.value = String(relation)
  activeTab.value = 'evidence'
  await nextTick()
  await runEvidence(true)
}

async function runPath() {
  loading.value = true
  clearError()
  try {
    const result = await getPath(pathEntity.value, 160)
    pathResult.value = result
    if (result?.found && Array.isArray(result?.relationships) && result.relationships.length > 0) {
      pathGraph.value = normalizeGraphPayload({
        nodes: result.nodes || [],
        links: (result.relationships || []).map((r) => ({
          source: r.start,
          target: r.end,
          type: r.type,
          relation_type: r.type,
          evidence_sentence: r?.properties?.evidence_sentence ?? null,
          source_document: r?.properties?.source_document ?? null,
          page: r?.properties?.page ?? null,
          confidence: r?.properties?.confidence ?? null,
          head_name: r.head_name || null,
          tail_name: r.tail_name || null,
        })),
      })
    } else {
      pathGraph.value = { nodes: [], links: [] }
    }
    await nextTick()
    renderPathChart()
  } catch (e) {
    setError(e)
  } finally {
    loading.value = false
  }
}

async function runEvidence(allowReverse = false) {
  loading.value = true
  clearError()
  try {
    const relationParam = ignoreRelationFilter.value ? null : (evidenceRelation.value || null)
    let results = await getEvidence(
      evidenceHead.value,
      evidenceTail.value,
      relationParam,
      50,
    )
    if (allowReverse && (!Array.isArray(results) || results.length === 0)) {
      results = await getEvidence(
        evidenceTail.value,
        evidenceHead.value,
        relationParam,
        50,
      )
      if (Array.isArray(results) && results.length > 0) {
        const oldHead = evidenceHead.value
        evidenceHead.value = evidenceTail.value
        evidenceTail.value = oldHead
      }
    }
    evidences.value = results
    if (allowReverse && Array.isArray(results) && results.length === 0) {
      error.value = '未命中证据，可能当前关系没有证据或方向不匹配。'
    }
  } catch (e) {
    setError(e)
  } finally {
    loading.value = false
  }
}

function barWidth(value, maxValue) {
  if (!maxValue) return '0%'
  return `${Math.max(6, Math.round((value / maxValue) * 100))}%`
}

function metricWidth(item) {
  const v = Number(item?.value || 0)
  if (item?.key === '证据覆盖率(%)') return barWidth(v, 100)
  if (item?.key === '实体类型数' || item?.key === '关系类型数') return barWidth(v, metricScale.value.maxTypeCount)
  if (item?.key === '节点数' || item?.key === '关系数' || item?.key === '带证据关系数') {
    return barWidth(v, metricScale.value.maxCount)
  }
  return barWidth(v, metricScale.value.maxCount)
}

onMounted(async () => {
  window.addEventListener('resize', resizeCharts)
  await refreshStats()
  await doSearch()
  await loadNeighbors('变构飞行器', { switchToEntityTab: false, target: 'overview' })
  await runPath()
  await runEvidence()
})

watch(activeTab, async () => {
  await nextTick()
  if (activeTab.value === 'overview') renderOverviewChart()
  if (activeTab.value === 'entity') renderEntityChart()
  if (activeTab.value === 'path') renderPathChart()
})

watch([overviewNodeLimit, overviewEdgeLimit], async () => {
  if (activeTab.value !== 'overview') return
  await nextTick()
  renderOverviewChart()
})

watch(entityGraph, async () => {
  if (activeTab.value !== 'entity') return
  await nextTick()
  renderEntityChart()
}, { deep: true })

watch(pathGraph, async () => {
  if (activeTab.value !== 'path') return
  await nextTick()
  renderPathChart()
}, { deep: true })

onBeforeUnmount(() => {
  window.removeEventListener('resize', resizeCharts)
  entityChart?.dispose()
  pathChart?.dispose()
  overviewChart?.dispose()
  entityChart = null
  pathChart = null
  overviewChart = null
})
</script>

<template>
  <div class="layout">
    <header class="topbar">
      <div class="brand">
        <div class="brandTitle">变构飞行器知识图谱</div>
        <div class="brandSub muted">Neo4j + FastAPI + Vue + ECharts 轻量展示系统</div>
      </div>
      <div class="tabs">
        <button class="tab" :class="{ on: activeTab === 'overview' }" @click="activeTab = 'overview'">项目总览</button>
        <button class="tab" :class="{ on: activeTab === 'entity' }" @click="activeTab = 'entity'">实体检索</button>
        <button class="tab" :class="{ on: activeTab === 'path' }" @click="activeTab = 'path'">关系路径</button>
        <button class="tab" :class="{ on: activeTab === 'evidence' }" @click="activeTab = 'evidence'">证据追溯</button>
      </div>
      <div class="right">
        <span class="chip mono" title="后端服务地址">API：{{ apiBaseUrlLabel }}</span>
      </div>
    </header>

    <div class="content">
      <aside class="sidebar">
        <div class="card">
          <div class="cardHeader">
            <div>图谱统计信息</div>
            <button class="btn" @click="refreshStats" :disabled="loading">刷新</button>
          </div>
          <div class="cardBody">
            <div class="kpiGrid">
              <div class="kpi">
                <div class="kpiLabel muted">节点总数</div>
                <div class="kpiValue">{{ stats?.node_count ?? '-' }}</div>
              </div>
              <div class="kpi">
                <div class="kpiLabel muted">关系总数</div>
                <div class="kpiValue">{{ stats?.relationship_count ?? '-' }}</div>
              </div>
            </div>
            <div class="sectionTitle muted">实体类型 Top10</div>
            <div class="chips">
              <span v-for="x in entityTypesTop" :key="x.label" class="chip mono chipColor" :style="chipStyle(x.label)">
                {{ toDisplayType(x.label) }} <span class="faint">{{ x.count }}</span>
              </span>
            </div>
            <div class="sectionTitle muted" style="margin-top: 10px">关系类型 Top10</div>
            <div class="chips">
              <span v-for="x in relTypesTop" :key="x.type" class="chip mono" :style="relChipStyle(x.type)">
                {{ x.type }} <span class="faint">{{ x.count }}</span>
              </span>
            </div>
            <div v-if="error" class="alert bad">
              <div class="alertTitle">提示</div>
              <div class="alertBody">{{ error }}</div>
            </div>
          </div>
        </div>

      </aside>

      <main class="main">
        <div class="card mainCard">
          <div class="cardHeader">
            <div class="muted">{{ activeTab === 'overview' ? '总览关键结果' : activeTab === 'entity' ? '实体检索与子图' : activeTab === 'path' ? '关系路径分析' : '证据追溯结果' }}</div>
            <div class="faint mono">{{ loading ? '加载中...' : '就绪' }}</div>
          </div>
          <div class="cardBody">
            <div v-if="activeTab === 'overview'" class="overview">
              <div class="card inner metricsTop">
                <div class="cardHeader"><div>关键结果指标统计</div></div>
                <div class="cardBody metricsBody">
                  <div v-for="x in keyMetricBars" :key="x.key" class="barRow">
                    <div class="barLabel">{{ x.key }}</div>
                    <div class="barTrack">
                      <div class="barFill blue" :style="{ width: metricWidth(x) }"></div>
                    </div>
                    <div class="barValue">{{ x.value }}</div>
                  </div>
                </div>
              </div>

              <div class="graphWrap overviewGraph" style="margin-top: 12px">
                <div class="graphHeader">
                  <div class="muted">默认子图：{{ overviewEntity }}</div>
                  <div class="graphControls">
                    <label class="ctl">
                      <span class="faint">节点上限</span>
                      <select v-model.number="overviewNodeLimit" class="select">
                        <option :value="20">20</option>
                        <option :value="40">40</option>
                        <option :value="60">60</option>
                        <option :value="80">80</option>
                      </select>
                    </label>
                    <label class="ctl">
                      <span class="faint">边上限</span>
                      <select v-model.number="overviewEdgeLimit" class="select">
                        <option :value="30">30</option>
                        <option :value="80">80</option>
                        <option :value="120">120</option>
                        <option :value="200">200</option>
                      </select>
                    </label>
                  </div>
                </div>
                <div v-if="overviewGraph.nodes.length === 0" class="emptyGraph muted">默认子图为空。</div>
                <div ref="overviewChartEl" class="chart"></div>
              </div>
            </div>

            <div v-else-if="activeTab === 'entity'" class="entityTab">
              <div class="row">
                <input v-model="searchName" class="input" placeholder="输入实体名（例如：变构飞行器 / 折叠构型 / 模型预测控制）" />
                <button class="btn primary" @click="doSearch" :disabled="loading">搜索</button>
                <button class="btn" @click="loadNeighbors(searchName)" :disabled="loading">加载子图</button>
              </div>
              <div class="split">
                <div class="card inner">
                  <div class="cardHeader">
                    <div>搜索结果</div>
                    <div class="faint mono">{{ searchResults.length }} 条</div>
                  </div>
                  <div class="cardBody">
                    <table class="table">
                      <thead>
                        <tr>
                          <th>实体名称</th>
                          <th>实体类型</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr v-for="x in searchResults" :key="x.id" class="clickRow" @click="loadNeighbors(x.name)">
                          <td class="mono">{{ x.name }}</td>
                          <td class="faint mono">{{ toDisplayType((x.labels || ['Entity'])[0]) }}</td>
                        </tr>
                        <tr v-if="searchResults.length === 0">
                          <td colspan="2" class="muted">未找到结果，请确认 Neo4j 已导入并尝试更短关键词。</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>
                <div class="graphWrap">
                  <div v-if="entityGraph.nodes.length === 0" class="emptyGraph muted">未命中邻居关系，请更换实体后重试。</div>
                  <div ref="entityChartEl" class="chart"></div>
                </div>
              </div>
            </div>

            <div v-else-if="activeTab === 'path'" class="pathTab">
              <div class="row pathRow">
                <input v-model="pathEntity" class="input" placeholder="输入实体（如：折叠构型）" />
                <button class="btn primary" @click="runPath" :disabled="loading">查询关联关系</button>
              </div>
              <div class="pathStack">
                <div class="graphWrap pathGraph">
                  <div v-if="pathGraph.nodes.length === 0" class="emptyGraph muted">当前暂无关系子图。</div>
                  <div ref="pathChartEl" class="chart"></div>
                </div>
                <div class="card inner" style="margin-top: 12px">
                  <div class="cardHeader"><div>关系结果</div></div>
                  <div class="cardBody">
                    <div v-if="pathResult?.found" class="muted">
                      查询成功：实体 {{ pathEntity }} 关联 {{ pathResult.relationships?.length || 0 }} 条关系，涉及 {{ pathResult.nodes?.length || 0 }} 个节点。
                    </div>
                    <div v-else class="muted">未找到该实体的关联关系。建议尝试：折叠构型、展开构型、模型预测控制、升阻比。</div>
                    <div v-if="pathResult?.found" class="pathList">
                      <div
                        class="pathRelationItem"
                        v-for="(r, idx) in pathResult.relationships"
                        :key="`path-rel-${idx}`"
                        :style="confidenceAccentStyle(r.properties?.confidence)"
                      >
                        <div class="mono faint">{{ idx + 1 }}. {{ r.head_name }} -[{{ r.type }}]-> {{ r.tail_name }}</div>
                        <div class="pathRelationMeta">
                          <span class="faint mono">{{ r.properties?.source_document || '-' }} / p{{ r.properties?.page ?? '-' }}</span>
                          <span class="faint mono">置信度：{{ r.properties?.confidence ?? '-' }}</span>
                          <button
                            class="btn xs"
                            @click="openEvidenceFromRelation({ head: r.head_name, tail: r.tail_name, relation: r.type })"
                          >
                            查看详情
                          </button>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            <div v-else class="evidenceTab">
              <div class="row evidenceRow">
                <input v-model="evidenceHead" class="input" placeholder="头实体（如：折叠构型）" />
                <input v-model="evidenceRelation" class="input" placeholder="关系类型可选（如：affects_metric）" />
                <input v-model="evidenceTail" class="input" placeholder="尾实体（如：升阻比）" />
                <label class="ctl" style="margin-left: 4px">
                  <input v-model="ignoreRelationFilter" type="checkbox" />
                  <span class="faint">不按关系类型过滤（显示所有）</span>
                </label>
                <button class="btn primary" @click="runEvidence" :disabled="loading">查询证据</button>
              </div>
              <div class="card inner" style="margin-top: 12px">
                <div class="cardHeader">
                  <div>证据句列表</div>
                  <div class="faint mono">{{ evidences.length }} 条</div>
                </div>
                <div class="cardBody">
                  <div v-if="evidences.length === 0" class="muted">
                    暂无证据返回。请先确认关系方向：`head -[relation]-> tail`。
                  </div>
                  <div v-for="(e, idx) in evidences" :key="idx" class="evidenceItem" :style="relAccentStyle(e.relation_type)">
                    <div class="evidenceTop">
                      <span class="chip mono" :style="chipStyle('Entity')">{{ e.relation_type }}</span>
                      <span class="faint mono">{{ e.source_document || '-' }} / p{{ e.page ?? '-' }}</span>
                      <span class="faint mono">置信度：{{ e.confidence ?? '-' }}</span>
                    </div>
                    <div class="evidenceText" v-for="(s, j) in e.evidence_sentences" :key="j">
                      {{ s }}
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </main>
    </div>
  </div>
</template>

<style scoped>
.layout {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}

.topbar {
  height: 68px;
  padding: 0 14px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.10);
  background: rgba(20, 23, 28, 0.96);
  display: grid;
  grid-template-columns: 1fr auto auto;
  align-items: center;
  gap: 12px;
  position: sticky;
  top: 0;
  z-index: 10;
  backdrop-filter: blur(12px);
}

.brandTitle {
  font-weight: 700;
  letter-spacing: 0.25px;
}

.brandSub {
  font-size: 12px;
}

.tabs {
  display: flex;
  gap: 8px;
  padding: 6px;
  border: 1px solid rgba(255, 255, 255, 0.10);
  background: rgba(17, 20, 26, 0.75);
  border-radius: 12px;
}

.tab {
  border: 1px solid transparent;
  background: transparent;
  padding: 8px 11px;
  border-radius: 10px;
  cursor: pointer;
  color: rgba(208, 214, 221, 0.80);
}

.tab.on {
  background: rgba(255, 111, 177, 0.20);
  border-color: rgba(255, 111, 177, 0.55);
  color: rgba(244, 247, 250, 0.94);
}

.content {
  display: grid;
  grid-template-columns: 400px minmax(0, 1fr);
  gap: 12px;
  padding: 12px;
  max-width: 1460px;
  margin: 0 auto;
  width: 100%;
}

.sidebar {
  position: sticky;
  top: 80px;
  align-self: start;
}

.mainCard {
  min-height: calc(100vh - 102px);
}

.sidebar .card {
  min-height: calc(100vh - 102px);
}

.kpiGrid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
  margin-bottom: 10px;
}

.kpi {
  border: 1px solid rgba(255, 255, 255, 0.12);
  background: rgba(26, 30, 36, 0.86);
  border-radius: 12px;
  padding: 10px;
}

.kpiValue {
  font-size: 21px;
  font-weight: 700;
  color: rgba(236, 240, 246, 0.94);
}

.sectionTitle {
  font-size: 12px;
  margin: 10px 0 6px;
}

.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.demoList {
  display: grid;
  grid-template-columns: 1fr;
  gap: 8px;
}

.inner {
  border-radius: 12px;
  box-shadow: none;
}

.row {
  display: grid;
  grid-template-columns: 1fr auto auto;
  gap: 10px;
  align-items: center;
}

.pathRow {
  grid-template-columns: 1fr auto;
}

.evidenceRow {
  grid-template-columns: 1fr 1fr 1fr auto;
}

.split {
  display: grid;
  grid-template-columns: 420px 1fr;
  gap: 12px;
  margin-top: 12px;
}

.pathStack {
  margin-top: 12px;
  display: flex;
  flex-direction: column;
}

.pathGraph .chart {
  height: 520px;
}

.graphWrap {
  border: 1px solid rgba(255, 255, 255, 0.10);
  border-radius: 14px;
  background: rgba(30, 34, 41, 0.92);
  overflow: hidden;
  position: relative;
}

.chart {
  height: 520px;
  width: 100%;
}

.emptyGraph {
  position: absolute;
  left: 0;
  right: 0;
  top: 48%;
  text-align: center;
  z-index: 1;
  pointer-events: none;
}

.clickRow {
  cursor: pointer;
}

.clickRow:hover {
  background: rgba(255, 111, 177, 0.12);
}

.alert {
  margin-top: 10px;
  border-radius: 12px;
  border: 1px solid rgba(245, 123, 123, 0.44);
  background: rgba(245, 123, 123, 0.12);
  padding: 10px;
}

.alertTitle {
  font-weight: 700;
  margin-bottom: 4px;
}

.pathList {
  margin-top: 10px;
  display: grid;
  gap: 8px;
}

.pathRelationItem {
  border: 1px solid rgba(176, 181, 190, 0.24);
  border-left: 4px solid rgba(255, 111, 177, 0.9);
  border-radius: 12px;
  background: rgba(28, 32, 39, 0.78);
  padding: 10px;
}

.pathRelationMeta {
  margin-top: 6px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.evidenceItem {
  padding: 10px 0;
  border-bottom: 1px solid rgba(160, 166, 177, 0.24);
}

.evidenceItem {
  border-left: 4px solid rgba(255, 111, 177, 0.9);
  padding: 12px;
  border-radius: 12px;
  background: rgba(28, 32, 39, 0.65);
  border: 1px solid rgba(255, 255, 255, 0.08);
  margin: 10px 0;
}

.evidenceTop {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-bottom: 6px;
}

.evidenceText {
  color: rgba(229, 232, 238, 0.94);
  background: rgba(28, 32, 39, 0.82);
  border: 1px solid rgba(154, 160, 171, 0.22);
  border-radius: 12px;
  padding: 10px;
  margin: 6px 0;
}

.barGrid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}

.overviewGrid {
  display: grid;
  grid-template-columns: 420px 1fr;
  gap: 12px;
  align-items: stretch;
}

.metricsCard {
  height: 100%;
}

.metricsTop {
  box-shadow: none;
}

.metricsBody {
  display: grid;
  grid-template-columns: 1fr 1fr;
  column-gap: 18px;
}

.graphHeader {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 12px;
  border-bottom: 1px solid rgba(148, 163, 184, 0.14);
}

.graphControls {
  display: flex;
  gap: 12px;
  align-items: center;
}

.ctl {
  display: inline-flex;
  gap: 8px;
  align-items: center;
}

.select {
  border: 1px solid rgba(148, 163, 184, 0.22);
  background: rgba(20, 24, 32, 0.7);
  color: rgba(222, 227, 236, 0.94);
  border-radius: 10px;
  padding: 6px 8px;
  outline: none;
}

.overviewGraph .chart {
  height: 640px;
}

.barRow {
  display: grid;
  grid-template-columns: 130px 1fr 48px;
  gap: 8px;
  align-items: center;
  margin: 8px 0;
}

.barLabel {
  color: rgba(244, 247, 250, 0.86);
  font-size: 12px;
}

.barTrack {
  height: 10px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.10);
  overflow: hidden;
}

.barFill {
  height: 100%;
  border-radius: 999px;
}

.barFill.cyan {
  background: rgba(124, 246, 255, 0.9);
}

.barFill.violet {
  background: rgba(177, 155, 255, 0.9);
}

.barFill.blue {
  background: rgba(255, 111, 177, 0.92);
}

.barFill.amber {
  background: rgba(255, 197, 110, 0.92);
}

.barValue {
  text-align: right;
  color: rgba(224, 228, 235, 0.96);
  font-size: 12px;
}

@media (max-width: 1200px) {
  .evidenceRow {
    grid-template-columns: 1fr 1fr;
  }
}

@media (max-width: 1100px) {
  .content {
    grid-template-columns: 1fr;
  }
  .sidebar {
    position: static;
  }
  .split {
    grid-template-columns: 1fr;
  }
  .barGrid {
    grid-template-columns: 1fr;
  }
  .overviewGrid {
    grid-template-columns: 1fr;
  }
  .metricsBody {
    grid-template-columns: 1fr;
  }
  .chart {
    height: 460px;
  }
  .topbar {
    grid-template-columns: 1fr;
    height: auto;
    padding: 10px 14px;
  }
}
</style>
