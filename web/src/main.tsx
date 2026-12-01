// Entry point. Toolchain skeleton (P6.2): shows the viewers of one job (?job=<id>); the screens
// replace it in the following steps.
import { render } from "preact";
import "./ui/tokens.css";
import { LayerView, PlateView } from "./ui/viewers.tsx";

function Harness() {
  const query = new URLSearchParams(location.search);
  const job = query.get("job");
  if (!job) return <p>PocketSlicer</p>;
  const id = encodeURIComponent(job);
  const bed = query.get("bed") ?? undefined;
  const log = (name: string) => (status: string) => {
    document.body.dataset[name] = status;
  };
  const style = { height: "400px" };
  return (
    <main>
      <div style={style}>
        <PlateView
          url={`api/jobs/${id}/plate`}
          bedShape={bed}
          label="plate"
          onStatus={log("plate")}
        />
      </div>
      <div style={style}>
        <LayerView
          url={`api/jobs/${id}/preview`}
          bedShape={bed}
          label="layers"
          layer={null}
          onStatus={log("layers")}
          onLoaded={(info) => {
            document.body.dataset.layerCount = String(info.layerCount);
          }}
        />
      </div>
      <style>{".viewer, .viewer canvas { display: block; width: 100%; height: 100%; }"}</style>
    </main>
  );
}

render(<Harness />, document.getElementById("app")!);
