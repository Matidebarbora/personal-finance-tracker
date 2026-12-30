import { BarChart, CustomChart, PieChart } from "echarts/charts";
import { AriaComponent, GridComponent, TooltipComponent } from "echarts/components";
import * as echarts from "echarts/core";
import { SVGRenderer } from "echarts/renderers";
import { useEffect, useRef } from "react";

echarts.use([BarChart, CustomChart, PieChart, AriaComponent, GridComponent, TooltipComponent, SVGRenderer]);

export default function Chart({ option, height, label }) {
  const ref = useRef(null);
  useEffect(() => {
    const chart = echarts.init(ref.current, null, { renderer: "svg" });
    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(ref.current);
    chart.setOption({ animation: !matchMedia("(prefers-reduced-motion: reduce)").matches, ...option });
    return () => {
      observer.disconnect();
      chart.dispose();
    };
  }, [option]);
  return <div ref={ref} style={{ height }} role="img" aria-label={label} />;
}
