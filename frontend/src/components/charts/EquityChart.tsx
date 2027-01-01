import { useEffect, useRef } from 'react'
import {
  AreaSeries,
  ColorType,
  CrosshairMode,
  LineStyle,
  createChart,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type Time,
  type UTCTimestamp,
} from 'lightweight-charts'
import { chartColors, readChartToken } from '@/lib/chartColors'
import type { EquityPoint } from '@/hooks/api/usePortfolio'

interface Props {
  points: readonly EquityPoint[]
  theme: 'light' | 'dark'
  onHover: (point?: EquityPoint) => void
  peak?: number | null
}

export function EquityChart({ points, theme, onHover, peak }: Props) {
  const container = useRef<HTMLDivElement>(null)
  const chart = useRef<IChartApi | null>(null)
  const area = useRef<ISeriesApi<'Area'> | null>(null)
  const peakLine = useRef<IPriceLine | null>(null)
  const pointBySec = useRef<Map<number, EquityPoint>>(new Map())

  useEffect(() => {
    const element = container.current
    if (!element) return
    const colors = chartColors(element)
    const api = createChart(element, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: colors.background },
        textColor: colors.text,
        fontFamily: colors.font,
        fontSize: 11,
        attributionLogo: false,
      },
      crosshair: { mode: CrosshairMode.Magnet },
      rightPriceScale: { borderVisible: false, minimumWidth: 64, scaleMargins: { top: 0.14, bottom: 0.1 } },
      timeScale: {
        borderVisible: false,
        minBarSpacing: 0.01,
        timeVisible: true,
        secondsVisible: false,
        fixLeftEdge: true,
        fixRightEdge: true,
        lockVisibleTimeRangeOnResize: true,
      },
      localization: { locale: 'zh-CN' },
      handleScroll: { mouseWheel: true, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false },
      handleScale: { axisPressedMouseMove: true, mouseWheel: true, pinch: true },
    })
    chart.current = api
    area.current = api.addSeries(AreaSeries, {
      lineWidth: 2,
      priceLineVisible: false,
      crosshairMarkerRadius: 4,
    })

    const handleCrosshair = (event: { time?: Time }) => {
      if (typeof event.time !== 'number') {
        onHover(undefined)
        return
      }
      onHover(pointBySec.current.get(event.time))
    }
    api.subscribeCrosshairMove(handleCrosshair)
    return () => {
      api.unsubscribeCrosshairMove(handleCrosshair)
      api.remove()
      chart.current = null
      area.current = null
      peakLine.current = null
    }
  }, [onHover])

  useEffect(() => {
    const api = chart.current
    const series = area.current
    const element = container.current
    if (!api || !series || !element) return
    const colors = chartColors(element)
    const token = points[points.length - 1].equity >= points[0].equity
      ? '--chart-equity-up' : '--chart-equity-down'
    const accent = readChartToken(token, element)
    api.applyOptions({
      layout: {
        background: { type: ColorType.Solid, color: colors.background },
        textColor: colors.text,
      },
      grid: {
        vertLines: { visible: false },
        horzLines: { color: colors.grid, style: 2 },
      },
      crosshair: {
        vertLine: { color: colors.crosshair, labelBackgroundColor: colors.crosshair },
        horzLine: { color: colors.crosshair, labelBackgroundColor: colors.crosshair },
      },
    })
    series.applyOptions({
      lineColor: accent,
      topColor: readChartToken(`${token}-top`, element),
      bottomColor: readChartToken(`${token}-bottom`, element),
      crosshairMarkerBackgroundColor: accent,
    })
    const lookup = new Map<number, EquityPoint>()
    const data: { time: UTCTimestamp; value: number }[] = []
    // 图表按 UTC 排刻度，与净值读数统一显示北京时间。
    let lastSec = -1
    for (const point of points) {
      const sec = Math.floor(Date.parse(point.ts) / 1000) + 8 * 3600
      if (!Number.isFinite(sec) || sec <= lastSec) continue
      lastSec = sec
      lookup.set(sec, point)
      data.push({ time: sec as UTCTimestamp, value: point.equity })
    }
    pointBySec.current = lookup
    series.setData(data)
    api.timeScale().fitContent()
    if (peakLine.current) {
      series.removePriceLine(peakLine.current)
      peakLine.current = null
    }
    if (peak != null && Number.isFinite(peak)) {
      peakLine.current = series.createPriceLine({
        price: peak,
        color: readChartToken('--chart-equity-peak', element),
        lineWidth: 1,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: false,
        title: '',
      })
    }
  }, [points, theme, peak])

  return (
    <div
      ref={container}
      data-testid="equity-canvas"
      role="img"
      aria-label="组合净值曲线"
      className="h-64 w-full min-w-0 sm:h-80"
    />
  )
}
