import { Chart } from "./components";

const COLORS = ["#1d6b64", "#c4622d", "#1a4f8b", "#8d261c", "#6b4c9a", "#8a5a32"];

export default function SignalChart({ time, channels, height = 260 }) {
  if (!time?.length || !channels?.length) return null;
  const data = channels.map((channel, index) => ({
    type: "scattergl",
    mode: time.length < 80 ? "lines+markers" : "lines",
    name: channel.name,
    x: time,
    y: channel.values,
    connectgaps: false,
    line: { color: COLORS[index % COLORS.length], width: 1.5 },
    marker: { size: 5 },
  }));
  return (
    <Chart
      height={height}
      data={data}
      config={{ scrollZoom: true, doubleClick: "reset" }}
      layout={{
        margin: { t: 12, r: 12, b: 42, l: 52 },
        xaxis: { title: "Seconds", zeroline: false },
        yaxis: { title: "Amplitude", zeroline: false },
        legend: { orientation: "h" },
      }}
    />
  );
}
