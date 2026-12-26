// 材料毛坯形态 / 规格档位相关的共享工具（原材料费管理、选择加工参数、零件编辑页共用）
//
// 各形态的规格维度（与后端 app/services/spec_dims.py 保持一致）：
// - 方件 SQUARE：长 × 宽 × 高（板件已并入方件，厚→高）
// - 圆件 ROD：高，直径
// - 圆管 TUBE：高，外直径，内直径
// - 按长度 LENGTH：直径（另按计费长度 mm × 元/mm 计费）
//
// 档位规格范围 spec_dims：{ length: [0, 100000], width: [3, 5], height: [0, 100000] }
// 区间按 [下限, 上限) 匹配；0 ~ OPEN_MAX 视为「不限」

export const OPEN_MAX = 100000

export const TIER_SHAPES = {
  SQUARE: {
    code: 'SQUARE',
    label: '方件',
    dims: [
      { key: 'length', label: '长' },
      { key: 'width', label: '宽' },
      { key: 'height', label: '高' },
    ],
    sep: ' × ',
    billing: 'WEIGHT',
    priceUnit: '元/kg',
    hint: '方件按 长 × 宽 × 高 录入规格区间，按重量计费（元/kg）',
  },
  ROD: {
    code: 'ROD',
    label: '圆件',
    dims: [
      { key: 'height', label: '高' },
      { key: 'diameter', label: '直径' },
    ],
    sep: '，',
    billing: 'WEIGHT',
    priceUnit: '元/kg',
    hint: '圆件按 高、直径 录入规格区间，按重量计费（元/kg）',
  },
  TUBE: {
    code: 'TUBE',
    label: '圆管',
    dims: [
      { key: 'height', label: '高' },
      { key: 'outer_diameter', label: '外直径' },
      { key: 'inner_diameter', label: '内直径' },
    ],
    sep: '，',
    billing: 'WEIGHT',
    priceUnit: '元/kg',
    hint: '圆管按 高、外直径、内直径 录入规格区间，按重量计费（元/kg）',
  },
  LENGTH: {
    code: 'LENGTH',
    label: '按长度',
    dims: [{ key: 'diameter', label: '直径' }],
    sep: '，',
    billing: 'LENGTH',
    priceUnit: '元/mm',
    hint: '按长度计费：计费长度(mm) × 单价(元/mm)，重量仅辅助校验；规格填直径',
  },
}

// 下拉顺序：方件 / 圆件 / 圆管 / 按长度
export const TIER_SHAPE_OPTIONS = [
  TIER_SHAPES.SQUARE,
  TIER_SHAPES.ROD,
  TIER_SHAPES.TUBE,
  TIER_SHAPES.LENGTH,
]

// 主维度（用于兼容旧字段 blank_spec_mm / spec_min / spec_max）
export const PRIMARY_DIM = {
  SQUARE: 'height',
  ROD: 'diameter',
  TUBE: 'outer_diameter',
  LENGTH: 'diameter',
}

export function shapeCode(shape) {
  return String(shape || '').trim().toUpperCase()
}

export function shapeMeta(shape) {
  const code = shapeCode(shape)
  return (
    TIER_SHAPES[code] || {
      code: '',
      label: '未指定',
      dims: [],
      sep: '，',
      billing: 'WEIGHT',
      priceUnit: '元/kg',
      hint: '',
    }
  )
}

export function shapeDims(shape) {
  return shapeMeta(shape).dims || []
}

export function round2(v) {
  const n = Number(v)
  if (!Number.isFinite(n)) return null
  return Math.round(n * 100) / 100
}

function fmtNum(v) {
  const n = Number(v)
  if (!Number.isFinite(n)) return ''
  return String(Math.round(n * 1000) / 1000)
}

export function isOpenRange(lo, hi) {
  return Number(lo) <= 0 && Number(hi) >= OPEN_MAX
}

function formatRange(rng) {
  if (!Array.isArray(rng) || rng.length !== 2) return ''
  const lo = Number(rng[0])
  const hi = Number(rng[1])
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) return ''
  if (isOpenRange(lo, hi)) return '不限'
  if (lo === hi) return fmtNum(lo)
  return `${fmtNum(lo)}~${fmtNum(hi)}`
}

// 旧档位（只有 spec_min / spec_max）→ 多维度范围
export function legacyTierDims(shape, specMin, specMax) {
  const code = shapeCode(shape) || 'SQUARE'
  const meta = shapeMeta(code)
  const lo = Number(specMin)
  const hi = Number(specMax)
  const out = {}
  meta.dims.forEach((d) => {
    if (code === 'SQUARE' && (d.key === 'width' || d.key === 'height')) out[d.key] = [lo, hi]
    else if ((code === 'ROD' || code === 'TUBE') && (d.key === 'diameter' || d.key === 'outer_diameter'))
      out[d.key] = [lo, hi]
    else if (code === 'LENGTH' && d.key === 'diameter') out[d.key] = [lo, hi]
    else out[d.key] = [0, OPEN_MAX]
  })
  return out
}

// 档位的多维度规格范围（优先 spec_dims，缺失按旧字段推导）
export function tierDims(tier) {
  if (!tier) return {}
  const code = shapeCode(tier.shape)
  const meta = shapeMeta(code)
  const raw = tier.spec_dims
  if (raw && typeof raw === 'object') {
    const ok = meta.dims.every((d) => Array.isArray(raw[d.key]) && raw[d.key].length === 2)
    if (ok) {
      const out = {}
      meta.dims.forEach((d) => {
        out[d.key] = [Number(raw[d.key][0]), Number(raw[d.key][1])]
      })
      return out
    }
  }
  return legacyTierDims(code, tier.spec_min, tier.spec_max)
}

export function dimsRangeText(shape, dims) {
  const meta = shapeMeta(shape)
  if (!meta.dims.length || !dims) return ''
  const parts = []
  meta.dims.forEach((d) => {
    const rng = dims[d.key]
    if (!rng) return
    const txt = formatRange(rng)
    if (!txt) return
    const open = isOpenRange(rng[0], rng[1])
    parts.push(`${d.label} ${txt}${open ? '' : 'mm'}`)
  })
  if (!parts.length) return ''
  return parts.join(meta.sep)
}

export function tierSpecRange(tier) {
  if (!tier) return ''
  return dimsRangeText(tier.shape, tierDims(tier))
}

export function tierLabel(tier) {
  if (!tier) return ''
  const meta = shapeMeta(tier.shape)
  const rng = tierSpecRange(tier)
  return `${meta.label}${rng ? ' ' + rng : ''}`
}

export function tierPriceText(tier) {
  if (!tier) return ''
  const meta = shapeMeta(tier.shape)
  const price = Number(tier.price)
  if (!Number.isFinite(price)) return ''
  const digits = meta.billing === 'LENGTH' ? 4 : 2
  return `¥${price.toFixed(digits)}${meta.priceUnit.replace('元/', '/')}`
}

// ---- 零件实际毛坯规格 ----

// 从零件（或表单）取各维度实际值；旧数据按 blank_spec_mm 推导
export function partBlankDims(spec, shapeOverride = '') {
  const shape = shapeCode(shapeOverride || spec?.blank_shape)
  const meta = shapeMeta(shape)
  const out = {}
  const raw = spec?.blank_dims && typeof spec.blank_dims === 'object' ? spec.blank_dims : {}
  const legacy = Number(spec?.blank_spec_mm)
  meta.dims.forEach((d) => {
    let v = raw[d.key]
    if (v === '' || v == null) {
      v = null
      if (Number.isFinite(legacy) && legacy > 0) {
        if (shape === 'SQUARE' && (d.key === 'width' || d.key === 'height')) v = legacy
        else if ((shape === 'ROD' || shape === 'TUBE') && (d.key === 'diameter' || d.key === 'outer_diameter'))
          v = legacy
        else if (shape === 'LENGTH' && d.key === 'diameter') v = legacy
      }
    }
    const n = Number(v)
    out[d.key] = v != null && v !== '' && Number.isFinite(n) && n > 0 ? n : null
  })
  return out
}

// 按当前形态清洗维度对象（只保留该形态的维度键，缺省为 null）
export function blankDimsForShape(shape, dims) {
  const meta = shapeMeta(shape)
  const out = {}
  meta.dims.forEach((d) => {
    const v = dims?.[d.key]
    const n = Number(v)
    out[d.key] = v != null && v !== '' && Number.isFinite(n) && n > 0 ? n : null
  })
  return out
}

export function blankPrimaryValue(shape, dims) {
  const code = shapeCode(shape)
  const key = PRIMARY_DIM[code]
  if (!key || !dims) return null
  const n = Number(dims[key])
  return Number.isFinite(n) && n > 0 ? n : null
}

// 仅保留当前形态有值（>0）的维度，用于接口提交
export function compactBlankDims(shape, dims) {
  const out = {}
  shapeMeta(shape).dims.forEach((d) => {
    const v = dims?.[d.key]
    const n = Number(v)
    if (v != null && v !== '' && Number.isFinite(n) && n > 0) out[d.key] = n
  })
  return Object.keys(out).length ? out : null
}

// 生成提交给后端的毛坯规格字段（blank_shape / blank_dims / blank_spec_mm / blank_length_mm）
export function blankPayload(spec) {
  const shape = shapeCode(spec?.blank_shape)
  if (!shape) return { blank_shape: null, blank_dims: null, blank_spec_mm: null, blank_length_mm: null }
  const dims = blankDimsForShape(shape, spec?.blank_dims)
  const len = Number(spec?.blank_length_mm)
  return {
    blank_shape: shape,
    blank_dims: compactBlankDims(shape, dims),
    blank_spec_mm: blankPrimaryValue(shape, dims),
    blank_length_mm: shape === 'LENGTH' && Number.isFinite(len) && len > 0 ? len : null,
  }
}

// 档位匹配：dims 可以是对象 {key: 值}，也兼容旧调用传入单个数字（按主维度）
export function findTier(material, shape, dimsInput) {
  const code = shapeCode(shape)
  const meta = shapeMeta(code)
  if (!material || !code || !meta.dims.length) return null
  let partDims = {}
  if (typeof dimsInput === 'number' || typeof dimsInput === 'string') {
    const pk = PRIMARY_DIM[code]
    const n = Number(dimsInput)
    if (pk && Number.isFinite(n) && n > 0) partDims[pk] = n
  } else if (dimsInput && typeof dimsInput === 'object') {
    partDims = {}
    Object.entries(dimsInput).forEach(([k, v]) => {
      const n = Number(v)
      if (Number.isFinite(n) && n > 0) partDims[String(k).toLowerCase()] = n
    })
  }
  const tiers = (material.spec_tiers || []).filter(
    (t) => t.is_active !== false && shapeCode(t.shape) === code
  )
  if (!tiers.length) return null
  const matches = (tier, strict) => {
    const td = tierDims(tier)
    let constrained = 0
    for (const d of meta.dims) {
      const rng = td[d.key]
      if (!rng) continue
      const lo = Number(rng[0])
      const hi = Number(rng[1])
      if (isOpenRange(lo, hi)) continue
      constrained += 1
      const v = partDims[d.key]
      if (v == null || v <= 0) return false
      if (v < lo) return false
      if (strict ? !(v < hi) : !(v <= hi)) return false
    }
    return constrained > 0
  }
  const pick = (strict) =>
    tiers
      .filter((t) => matches(t, strict))
      .sort((a, b) => {
        const spec = (tier) => {
          const td = tierDims(tier)
          const constrained = meta.dims
            .map((d) => td[d.key])
            .filter((rng) => rng && !isOpenRange(rng[0], rng[1]))
          return [
            -constrained.length,
            constrained.reduce((s, rng) => s + (Number(rng[1]) - Number(rng[0])), 0),
            constrained.reduce((s, rng) => s + Number(rng[0]), 0),
          ]
        }
        const sa = spec(a)
        const sb = spec(b)
        for (let i = 0; i < sa.length; i += 1) {
          if (sa[i] !== sb[i]) return sa[i] - sb[i]
        }
        return 0
      })
  const hit = pick(true)[0] || pick(false)[0]
  return hit || null
}

function parseDims(dims) {
  if (!dims) return []
  const vals = [dims.length_mm, dims.width_mm, dims.height_mm]
    .map((v) => Number(v))
    .filter((v) => Number.isFinite(v) && v > 0)
    .sort((a, b) => a - b)
  return vals
}

function collectText(annotations) {
  if (!Array.isArray(annotations)) return ''
  return annotations
    .map((a) => `${a?.raw_text || ''} ${a?.normalized_text || ''}`)
    .join(' ')
}

function posNum(v) {
  const n = Number(v)
  return Number.isFinite(n) && n > 0 ? n : null
}

// 按图纸 / 3D 推荐毛坯形态与各维度规格（人工可在参数弹窗中修改）
// 返回值：{ blank_shape, blank_dims, blank_spec_mm, blank_length_mm }
export function recommendBlankSpec({
  category,
  dims,
  annotations,
  volume_mm3,
  material,
  forceShape,
} = {}) {
  const vals = parseDims(dims) // 升序 [小, 中, 大]
  const texts = collectText(annotations)
  const cat = String(category || 'CNC').trim().toUpperCase()
  const tiers = (material?.spec_tiers || []).filter((t) => t.is_active !== false)
  const hasShapeTier = (shape) => tiers.some((t) => shapeCode(t.shape) === shape)

  const smallest = vals.length ? vals[0] : null
  const middle = vals.length >= 2 ? vals[1] : null
  const longest = vals.length ? vals[vals.length - 1] : null

  // 标注：板厚 δ5 / 板厚 5 / t=5（板件已并入方件，厚→高）
  let annThick = null
  const mThick = texts.match(/(?:板厚|厚度|厚|δ|t)\s*[:：=＝]?\s*(\d+(?:\.\d+)?)\s*(?:mm)?/i)
  if (mThick) annThick = posNum(mThick[1])
  // 标注：直径 / 外径 / 内径
  let annDia = null
  const mDia = texts.match(/(?:外径|外直径|棒径|棒料直径|原材料直径|直径)\s*[:：=＝]?\s*[ΦφØ]?\s*(\d+(?:\.\d+)?)\s*(?:mm)?/i)
  if (mDia) annDia = posNum(mDia[1])
  let annOuter = null
  const mOuter = texts.match(/(?:外径|外直径|外圆直径)\s*[:：=＝]?\s*[ΦφØ]?\s*(\d+(?:\.\d+)?)\s*(?:mm)?/i)
  if (mOuter) annOuter = posNum(mOuter[1])
  let annInner = null
  const mInner = texts.match(/(?:内径|内直径|内孔直径|内孔)\s*[:：=＝]?\s*[ΦφØ]?\s*(\d+(?:\.\d+)?)\s*(?:mm)?/i)
  if (mInner) annInner = posNum(mInner[1])
  const tubeHint = /圆管|无缝管|焊管|管材|空心管|管料/.test(texts)
  const volume = posNum(volume_mm3)

  const computeDims = (shape) => {
    const meta = shapeMeta(shape)
    const out = {}
    const set = (key, value) => {
      if (meta.dims.some((d) => d.key === key)) out[key] = posNum(value)
    }
    if (shape === 'ROD') {
      // 圆件：高=最大边，直径=标注直径或较小两边平均值
      set('height', longest)
      set('diameter', annDia ?? (vals.length >= 2 ? round2((vals[0] + vals[1]) / 2) : smallest))
    } else if (shape === 'SQUARE') {
      // 方件：长=最大边，宽=中间边，高=最小边（板厚标注优先作为高/厚）
      set('length', longest)
      set('width', middle)
      set('height', annThick ?? smallest)
    } else if (shape === 'TUBE') {
      const od = annOuter ?? annDia ?? (vals.length >= 2 ? middle : smallest)
      let id = annInner
      if (!id && od && longest && volume) {
        // 由 3D 体积反推内径：V = π/4 × (OD² - ID²) × H
        const innerSq = od * od - (4 * volume) / (Math.PI * longest)
        if (innerSq > 0) id = round2(Math.sqrt(innerSq))
      }
      set('height', longest)
      set('outer_diameter', od)
      set('inner_diameter', id)
    } else if (shape === 'LENGTH') {
      set('diameter', annDia ?? annOuter ?? (vals.length >= 2 ? round2((vals[0] + vals[1]) / 2) : smallest))
    }
    return out
  }

  let shape = shapeCode(forceShape)
  if (!shape) {
    // 图纸/3D 判断形态（板件已并入方件）
    if (tubeHint || annInner != null) {
      shape = 'TUBE'
    } else if (cat === 'SHEET_METAL') {
      shape = 'SQUARE'
    } else if (cat === 'LATHE') {
      shape = 'ROD'
    } else if (vals.length === 3) {
      const [a, b, c] = vals
      if (c / a >= 3 && b / a <= 1.6) {
        // 细长件：截面接近正方形（两边相差 ≤5%）且材料维护了方件档位 → 方件；否则圆件
        const squareish = b / a >= 0.95 && b / a <= 1.05
        shape = squareish && hasShapeTier('SQUARE') ? 'SQUARE' : 'ROD'
      } else {
        shape = 'SQUARE'
      }
    } else {
      shape = 'SQUARE'
    }

    // 当前材料未维护推荐形态的档位时，按材料已维护的档位形态回退推荐
    if (tiers.length && !hasShapeTier(shape)) {
      if (shape === 'ROD' && hasShapeTier('SQUARE')) shape = 'SQUARE'
      else if (shape === 'ROD' && hasShapeTier('TUBE')) shape = 'TUBE'
      else if (hasShapeTier('LENGTH')) shape = 'LENGTH'
    }
  }

  const dimsOut = computeDims(shape)
  // 只保留有值的维度；未算出的维度留空由人工填写
  const cleaned = {}
  Object.entries(dimsOut).forEach(([k, v]) => {
    if (v != null && Number.isFinite(Number(v)) && Number(v) > 0) cleaned[k] = round2(v)
  })
  const meta = shapeMeta(shape)
  const pk = PRIMARY_DIM[shape]
  const spec = pk && cleaned[pk] != null ? cleaned[pk] : null
  const length = shape === 'LENGTH' && meta.billing === 'LENGTH' && longest != null ? Math.round(Number(longest) * 10) / 10 : null
  return {
    blank_shape: shape,
    blank_dims: cleaned,
    blank_spec_mm: spec,
    blank_length_mm: length,
  }
}

// 零件参数区展示文案
export function blankSpecText(spec) {
  if (!spec || !spec.blank_shape) return '未指定（按基础价）'
  const shape = shapeCode(spec.blank_shape)
  const meta = shapeMeta(shape)
  const dims = partBlankDims(spec)
  if (!meta.dims.length) return meta.label
  let hasNumber = false
  const parts = meta.dims.map((d) => {
    const v = dims[d.key]
    if (v != null) {
      hasNumber = true
      return `${d.label} ${fmtNum(v)}mm`
    }
    return `${d.label} 未填`
  })
  let txt = `${meta.label} ${parts.join(meta.sep)}`
  if (meta.billing === 'LENGTH') {
    const len = Number(spec.blank_length_mm)
    txt += ` × 计费长度 ${Number.isFinite(len) && len > 0 ? fmtNum(len) + 'mm' : '未填'}`
  }
  return txt
}
