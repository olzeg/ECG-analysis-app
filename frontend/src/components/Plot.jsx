import { useEffect, useRef } from "react";
import Plotly from "plotly.js-dist-min";

export default function Plot(props) {
  const divRef = useRef(null);

  const handlersRef = useRef({});
  handlersRef.current = { onRelayout: props.onRelayout, onSelected: props.onSelected };

  useEffect(() => {
    const div = divRef.current;
    Plotly.newPlot(div, [], {}, { responsive: true, displaylogo: false });
    div.on("plotly_relayout", function (event) {
      if (handlersRef.current.onRelayout) handlersRef.current.onRelayout(event);
    });
    div.on("plotly_selected", function (event) {
      if (handlersRef.current.onSelected) handlersRef.current.onSelected(event);
    });
    div.on("plotly_deselect", function () {
      if (handlersRef.current.onSelected) handlersRef.current.onSelected(null);
    });
    return function () {
      Plotly.purge(div);
    };
  }, []);

  useEffect(() => {
    const layout = Object.assign(
      {
        margin: { l: 55, r: 20, t: 30, b: 45 },
        paper_bgcolor: "#ffffff",
        plot_bgcolor: "#ffffff",
        font: { family: "Segoe UI, Roboto, Arial, sans-serif", size: 12, color: "#334155" },
      },
      props.layout
    );
    Plotly.react(divRef.current, props.data, layout, { responsive: true, displaylogo: false });
  }, [props.data, props.layout]);

  return <div ref={divRef} style={{ width: "100%", height: props.height || 360 }} />;
}
