import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
type Item = {
  id: string;
  position: { x: number; y: number };
  data: { label: string; state?: string; autoscale?: boolean; pending_replicas?: number; replicas?: number; monthly?: number };
};
export default function SpatialView({
  nodes,
  edges,
}: {
  nodes: Item[];
  edges: { source: string; target: string }[];
}) {
  const host = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!host.current) return;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: true,
        powerPreference: "low-power",
      });
    } catch {
      setFailed(true);
      return;
    }
    const root = host.current;
    const scene = new THREE.Scene();
    scene.background = new THREE.Color("#e9e5df");
    const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 300);
    camera.position.set(9, 10, 13);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = false;
    controls.minDistance = 5;
    controls.maxDistance = 60;
    renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
    renderer.shadowMap.enabled = true;
    root.appendChild(renderer.domElement);
    scene.add(new THREE.HemisphereLight("#fff8ef", "#8a7b6a", 3));
    const light = new THREE.DirectionalLight("#fff7ea", 4);
    light.position.set(4, 12, 6);
    scene.add(light);
    const positions = new Map<string, THREE.Vector3>();
    const bounds = new THREE.Box3();
    nodes.forEach((n) => {
      const p = new THREE.Vector3(n.position.x / 140, 0, n.position.y / 140);
      positions.set(n.id, p);
      bounds.expandByPoint(p);
    });
    const center = bounds.isEmpty()
      ? new THREE.Vector3()
      : bounds.getCenter(new THREE.Vector3());
    nodes.forEach((n) => {
      const p = positions.get(n.id)!.clone().sub(center);
      const group = new THREE.Group();
      group.position.copy(p);
      const count = Math.min(Math.max(n.data.replicas || 1, n.data.pending_replicas || 1), 12);
      const elastic = n.data.autoscale;
      const color =
        n.data.state === "failed"
          ? "#dc2626"
          : n.data.state === "degraded"
            ? "#d69e00"
            : "#15803d";
      if (elastic) {
        const outline = new THREE.LineLoop(
          new THREE.BufferGeometry().setFromPoints([
            new THREE.Vector3(-1.3,.03,-.9), new THREE.Vector3(1.3,.03,-.9),
            new THREE.Vector3(1.3,.03,Math.max(1,Math.ceil(count/3))*.55-.4),
            new THREE.Vector3(-1.3,.03,Math.max(1,Math.ceil(count/3))*.55-.4),
          ]), new THREE.LineBasicMaterial({color})
        );
        group.add(outline);
      }
      for (let i = 0; i < count; i++) {
        const mesh = new THREE.Mesh(
          new THREE.BoxGeometry(elastic ? .65 : 1.35, 0.23, elastic ? .4 : .95),
          new THREE.MeshStandardMaterial({
            color: i >= (n.data.replicas || 1) ? "#3b82f6" : color,
            metalness: 0.25,
            roughness: 0.35,
          }),
        );
        if (elastic) mesh.position.set((i % 3 - 1) * .8, .15, Math.floor(i / 3) * .55 - .5);
        else mesh.position.y = 0.15 + i * 0.3;
        group.add(mesh);
      }
      scene.add(group);
      const cv = document.createElement("canvas");
      cv.width = 512;
      cv.height = 160;
      const ctx = cv.getContext("2d")!;
      ctx.fillStyle = "#faf8f4";
      ctx.fillRect(0, 0, 512, 160);
      ctx.fillStyle = "#282c30";
      ctx.font = "bold 28px sans-serif";
      ctx.fillText(n.data.label.slice(0, 29), 20, 47);
      ctx.font = "22px monospace";
      ctx.fillText(
        `${n.data.replicas || 1} replicas · ${n.data.state || "ready"}`,
        20,
        87,
      );
      ctx.fillText(`$${((n.data.monthly || 0) / 730).toFixed(4)}/hr`, 20, 124);
      const sprite = new THREE.Sprite(
        new THREE.SpriteMaterial({
          map: new THREE.CanvasTexture(cv),
          depthTest: false,
        }),
      );
      sprite.scale.set(2.8, 0.875, 1);
      sprite.position.set(p.x, elastic ? 1.4 : count * 0.3 + 0.9, p.z);
      scene.add(sprite);
    });
    edges.forEach((e) => {
      if (!positions.has(e.source) || !positions.has(e.target)) return;
      const a = positions.get(e.source)!.clone().sub(center),
        b = positions.get(e.target)!.clone().sub(center);
      a.y = 0.08;
      b.y = 0.08;
      scene.add(
        new THREE.Line(
          new THREE.BufferGeometry().setFromPoints([a, b]),
          new THREE.LineBasicMaterial({ color: "#a99885" }),
        ),
      );
    });
    const grid = new THREE.GridHelper(50, 50, "#c3b8a7", "#d9d0c3");
    scene.add(grid);
    const draw = () => renderer.render(scene, camera);
    const size = () => {
      renderer.setSize(root.clientWidth, root.clientHeight);
      camera.aspect = root.clientWidth / root.clientHeight;
      camera.updateProjectionMatrix();
      draw();
    };
    const observer = new ResizeObserver(size);
    observer.observe(root);
    controls.addEventListener("change", draw);
    size();
    return () => {
      observer.disconnect();
      controls.dispose();
      scene.traverse((o) => {
        if (
          o instanceof THREE.Mesh ||
          o instanceof THREE.Line ||
          o instanceof THREE.Sprite
        ) {
          if ("geometry" in o) o.geometry.dispose();
          const materials = Array.isArray(o.material)
            ? o.material
            : [o.material];
          materials.forEach((m) => {
            if ("map" in m) (m.map as THREE.Texture | null)?.dispose();
            m.dispose();
          });
        }
      });
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [nodes, edges]);
  return (
    <div className="spatial-view" ref={host}>
      {failed ? (
        <div className="spatial-fallback">
          3D rendering is unavailable. Switch to Canvas to explore the same
          architecture.
        </div>
      ) : (
        <span className="spatial-caption">
          SPATIAL OBSERVATORY · Drag to orbit · Scroll to zoom · Stacks
          represent replicas
        </span>
      )}
    </div>
  );
}
