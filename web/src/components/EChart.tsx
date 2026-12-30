import { useEffect, useRef } from "react";
import * as echarts from "echarts/core";
import { BarChart, HeatmapChart, LineChart, PieChart, ScatterChart } from "echarts/charts";
import {
  GridComponent,
  LegendComponent,
  MarkLineComponent,
  MarkPointComponent,
  TooltipComponent,
  VisualMapComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import type { EChartsOption } from "echarts";

echarts.use([
  LineChart,
  PieChart,
  BarChart,
  ScatterChart,
  HeatmapChart,
  TooltipComponent,
  LegendComponent,
  GridComponent,
  VisualMapComponent,
  MarkPointComponent,
  MarkLineComponent,
  CanvasRenderer,
]);

interface EChartProps {
  option: EChartsOption;
  height?: number | string;
  dark?: boolean;
  className?: string;
  onChartClick?: (params: Record<string, unknown>) => void;
}

export function EChart({ option, height = 300, dark = false, className, onChartClick }: EChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const instanceRef = useRef<echarts.ECharts | null>(null);
  const clickRef = useRef(onChartClick);
  clickRef.current = onChartClick;

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const chart = echarts.init(el, dark ? "dark" : undefined, { renderer: "canvas" });
    instanceRef.current = chart;

    chart.on("click", (params: unknown) => {
      if (clickRef.current && params && typeof params === "object") {
        clickRef.current(params as Record<string, unknown>);
      }
    });

    const ro = new ResizeObserver(() => {
      chart.resize();
    });
    ro.observe(el);

    return () => {
      ro.disconnect();
      chart.dispose();
      instanceRef.current = null;
    };
  }, [dark]);

  useEffect(() => {
    if (!instanceRef.current) return;
    instanceRef.current.setOption(
      {
        backgroundColor: "transparent",
        ...option,
      } as echarts.EChartsCoreOption,
      { notMerge: true, lazyUpdate: true }
    );
  }, [option, dark]);

  return (
    <div
      ref={containerRef}
      style={{ width: "100%", height: typeof height === "number" ? `${height}px` : height }}
      className={className}
    />
  );
}
