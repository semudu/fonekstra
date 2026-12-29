import { useEffect, useRef } from "react";
import * as echarts from "echarts";
import type { EChartsOption } from "echarts";

interface EChartProps {
  option: EChartsOption;
  height?: number | string;
  dark?: boolean;
  className?: string;
}

export function EChart({ option, height = 300, dark = false, className }: EChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const instanceRef = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const chart = echarts.init(el, dark ? "dark" : undefined, { renderer: "canvas" });
    instanceRef.current = chart;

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
      },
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
