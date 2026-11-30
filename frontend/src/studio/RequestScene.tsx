import { useEffect, useRef, useState } from "react";
import * as THREE from "three";

/** A spatial illustration of the configured path, never fabricated telemetry. */
export default function RequestScene({
  active,
  faulted,
  selected,
  onSelect,
  story,
}: {
  story?: { title: string; text: string; visible: boolean };
  active: boolean;
  faulted: boolean;
  selected: number;
  onSelect: (n: number) => void;
}) {
  const host = useRef<HTMLDivElement>(null);
  const state = useRef({ active, faulted, selected });
  state.current = { active, faulted, selected };
  const [fallback, setFallback] = useState(false);
  useEffect(() => {
    const el = host.current!;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        alpha: true,
        antialias: true,
        powerPreference: "low-power",
      });
    } catch {
      setFallback(true);
      return;
    }
    renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene(),
      camera = new THREE.PerspectiveCamera(34, 1, 0.1, 100);
    camera.position.set(0, 5, 13);
    camera.lookAt(0, 0, 0);
    scene.add(new THREE.HemisphereLight(0xdceaff, 0x222b42, 3));
    const light = new THREE.DirectionalLight(0xffffff, 6);
    light.position.set(-4, 6, 4);
    scene.add(light);
    const rim = new THREE.PointLight(0x5d88ff, 45);
    rim.position.set(3, 2, -1);
    scene.add(rim);
    const group = new THREE.Group();
    scene.add(group);
    const silver = new THREE.MeshStandardMaterial({
      color: 0xb4c1d4,
      metalness: 0.86,
      roughness: 0.23,
    });
    const glass = new THREE.MeshStandardMaterial({
      color: 0x7b9bff,
      metalness: 0.5,
      roughness: 0.2,
    });
    const items: THREE.Group[] = [];
    for (let i = 0; i < 3; i++) {
      const item = new THREE.Group();
      item.position.x = (i - 1) * 4;
      group.add(item);
      items.push(item);
      const base = new THREE.Mesh(
        new THREE.CylinderGeometry(1.12, 1.12, 0.12, 64),
        silver,
      );
      base.position.y = -0.8;
      item.add(base);
      if (i === 0) {
        for (let j = 0; j < 3; j++) {
          const ring = new THREE.Mesh(
            new THREE.TorusGeometry(0.65 + j * 0.12, 0.065, 16, 72),
            j === 1 ? glass : silver,
          );
          ring.rotation.y = j * 0.6;
          ring.rotation.x = j * 0.4;
          item.add(ring);
        }
        item.add(new THREE.Mesh(new THREE.SphereGeometry(0.28, 32, 24), glass));
      } else if (i === 1) {
        const cube = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), silver);
        cube.rotation.set(0.2, 0.6, 0.2);
        item.add(cube);
        const edges = new THREE.LineSegments(
          new THREE.EdgesGeometry(cube.geometry),
          new THREE.LineBasicMaterial({ color: 0xabc7ff }),
        );
        edges.rotation.copy(cube.rotation);
        edges.scale.setScalar(1.02);
        item.add(edges);
      } else {
        for (let j = 0; j < 3; j++) {
          const disk = new THREE.Mesh(
            new THREE.CylinderGeometry(0.65, 0.65, 0.22, 64),
            j === 1 ? glass : silver,
          );
          disk.position.y = (j - 1) * 0.38;
          item.add(disk);
        }
      }
    }
    const line = new THREE.Line(
      new THREE.BufferGeometry().setFromPoints([
        new THREE.Vector3(-4, -0.7, 0),
        new THREE.Vector3(4, -0.7, 0),
      ]),
      new THREE.LineBasicMaterial({ color: 0x4b6086 }),
    );
    group.add(line);
    const particles = Array.from({ length: 28 }, (_, i) => {
      const mesh = new THREE.Mesh(
        new THREE.SphereGeometry(0.035, 8, 6),
        new THREE.MeshBasicMaterial({ color: 0x93b7ff }),
      );
      mesh.position.set(-4 + (i / 28) * 8, -0.7, 0);
      group.add(mesh);
      return mesh;
    });
    const dustPoints = new Float32Array(180 * 3);
    for (let i = 0; i < 180; i++) {
      dustPoints[i * 3] = (Math.random() - 0.5) * 22;
      dustPoints[i * 3 + 1] = (Math.random() - 0.5) * 7;
      dustPoints[i * 3 + 2] = -2 - Math.random() * 5;
    }
    const dustGeo = new THREE.BufferGeometry();
    dustGeo.setAttribute("position", new THREE.BufferAttribute(dustPoints, 3));
    const dust = new THREE.Points(
      dustGeo,
      new THREE.PointsMaterial({
        color: 0x8a9dc9,
        size: 0.018,
        transparent: true,
        opacity: 0.5,
      }),
    );
    scene.add(dust);
    const resize = new ResizeObserver(() => {
      const w = el.clientWidth,
        h = el.clientHeight;
      renderer.setSize(w, h);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
    });
    resize.observe(el);
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    let visible = true,
      px = 0,
      py = 0,
      frame = 0;
    const observer = new IntersectionObserver(
      ([e]) => (visible = e.isIntersecting),
    );
    observer.observe(el);
    const pointer = (e: PointerEvent) => {
      const r = el.getBoundingClientRect();
      px = (e.clientX - r.left) / r.width - 0.5;
      py = (e.clientY - r.top) / r.height - 0.5;
    };
    el.addEventListener("pointermove", pointer);
    const render = (ms: number) => {
      frame = requestAnimationFrame(render);
      if (!visible || document.hidden) return;
      const t = motion.matches ? 0 : ms * 0.001;
      group.rotation.y +=
        ((motion.matches ? 0 : px * 0.12) - group.rotation.y) * 0.04;
      group.rotation.x +=
        ((motion.matches ? 0 : py * 0.07) - group.rotation.x) * 0.04;
      items.forEach((item, i) => {
        item.position.y =
          Math.sin(t * 0.7 + i) * 0.06 +
          (state.current.selected === i ? 0.12 : 0);
        if (i === 0) item.rotation.y = t * 0.12;
      });
      particles.forEach((p, i) => {
        p.position.x =
          -4 + (((t * (state.current.active ? 0.8 : 0.2) + i / 28) * 8) % 8);
        (p.material as THREE.MeshBasicMaterial).color.set(
          state.current.faulted && p.position.x > 1 ? 0xff5a69 : 0x93b7ff,
        );
      });
      renderer.render(scene, camera);
    };
    frame = requestAnimationFrame(render);
    return () => {
      cancelAnimationFrame(frame);
      resize.disconnect();
      observer.disconnect();
      el.removeEventListener("pointermove", pointer);
      scene.traverse((obj) => {
        if (
          obj instanceof THREE.Mesh ||
          obj instanceof THREE.Line ||
          obj instanceof THREE.Points
        ) {
          obj.geometry.dispose();
          const mats = Array.isArray(obj.material)
            ? obj.material
            : [obj.material];
          mats.forEach((m) => m.dispose());
        }
      });
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, []);
  return (
    <div className="request-scene">
      <div ref={host} className="request-webgl" aria-hidden="true" />
      {fallback && (
        <div className="scene-fallback" aria-hidden="true">
          ◉ ───── ◈ ───── ▤
        </div>
      )}
      <div className="scene-labels">
        {["HTTP request", "Your handler", "Dependency"].map((label, i) => (
          <button
            key={label}
            onClick={() => onSelect(i)}
            aria-pressed={selected === i}
          >
            <span>0{i + 1}</span>
            {label}
            <small>
              {
                [
                  "Gateway v2 contract",
                  "Isolated execution",
                  "Scoped fault injection",
                ][i]
              }
            </small>
          </button>
        ))}
      </div>
      {story?.visible && (
        <div className={`scene-story stage-${selected}`} role="status">
          <span>
            RECORDED REQUEST ·{" "}
            {selected === 2
              ? "DEPENDENCY"
              : selected === 1
                ? "HANDLER"
                : "ENTRY"}
          </span>
          <strong>{story.title}</strong>
          <p>{story.text}</p>
        </div>
      )}
      <span className="scene-caption">
        INTERACTIVE PATH ILLUSTRATION · SELECT A STAGE
      </span>
    </div>
  );
}
