'use client';
import { useEffect, useRef, useState } from 'react';
import { RotateCcw, ZoomIn, ZoomOut } from 'lucide-react';
import s from './catalog.module.scss';

export function Model({ url, poster }: { url: string; poster?: string }) {
  const host = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState('Готовим модель…');
  const tools = useRef({
    reset: () => {},
    zoom: (_k: number) => {
      void _k;
    },
  });
  useEffect(() => {
    let alive = true,
      dispose = () => {};
    const box = host.current!;
    async function load() {
      if (!document.createElement('canvas').getContext('webgl2')) {
        setStatus('WebGL 2 недоступен. Характеристики и документы можно открыть ниже.');
        return;
      }
      const [THREE, { GLTFLoader }, { OrbitControls }] = await Promise.all([
        import('three'),
        import('three/examples/jsm/loaders/GLTFLoader.js'),
        import('three/examples/jsm/controls/OrbitControls.js'),
      ]);
      const scene = new THREE.Scene();
      const model = (await new GLTFLoader().loadAsync(url)).scene;
      const release = () =>
        model.traverse((obj) => {
          if (obj instanceof THREE.Mesh) {
            obj.geometry.dispose();
            for (const mat of [obj.material].flat()) mat.dispose();
          }
        });
      if (!alive) {
        release();
        return;
      }
      const bounds = new THREE.Box3().setFromObject(model);
      const size = bounds.getSize(new THREE.Vector3());
      model.position.sub(bounds.getCenter(new THREE.Vector3()));
      scene.add(model);
      const radius = size.length() / 2;
      const camera = new THREE.PerspectiveCamera(33, 1, radius * 0.005, radius * 60);
      const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
      renderer.setPixelRatio(Math.min(2, window.devicePixelRatio));
      renderer.domElement.setAttribute('aria-label', 'Трёхмерная модель изделия');
      renderer.domElement.dataset.mm = [size.x, size.z, size.y]
        .map((n) => (n * 1000).toFixed(1))
        .join(',');
      box.appendChild(renderer.domElement);
      scene.add(new THREE.HemisphereLight(0xf4fcff, 0xb5cada, 2.35));
      const sun = new THREE.DirectionalLight(0xfff9ed, 2.25);
      sun.position.set(-2, 4, 3);
      scene.add(sun);
      const rim = new THREE.DirectionalLight(0xe6f8ff, 1.5);
      rim.position.set(1, 2, -2);
      scene.add(rim);
      const controls = new OrbitControls(camera, renderer.domElement);
      controls.minDistance = radius * 1.15;
      controls.maxDistance = radius * 14;
      controls.enablePan = false;
      const draw = () => renderer.render(scene, camera);
      const reset = () => {
        camera.position
          .set(-1.6, 0.93, 2.6)
          .normalize()
          .multiplyScalar((radius * 3.65) / Math.min(1, camera.aspect));
        camera.lookAt(0, 0, 0);
        controls.update();
        draw();
      };
      tools.current = {
        reset,
        zoom: (k: number) => {
          camera.position.multiplyScalar(k);
          controls.update();
          draw();
        },
      };
      const resize = () => {
        const w = box.clientWidth,
          h = box.clientHeight;
        if (!w || !h) return;
        renderer.setSize(w, h);
        camera.aspect = w / h;
        camera.updateProjectionMatrix();
        reset();
      };
      resize();
      const observer = new ResizeObserver(resize);
      observer.observe(box);
      controls.addEventListener('change', draw);
      dispose = () => {
        observer.disconnect();
        controls.dispose();
        release();
        renderer.dispose();
        renderer.domElement.remove();
      };
      setStatus('');
    }
    setStatus('Готовим модель…');
    load().catch(() => {
      if (alive) setStatus('Не удалось открыть модель. Доступны чертёж и паспорт.');
    });
    return () => {
      alive = false;
      dispose();
    };
  }, [url]);
  return (
    <div className={s.model}>
      <div className={s.viewport} ref={host} />
      {status ? (
        <div className={s.fallback}>
          <div className={s.picture} style={{ backgroundImage: poster ? 'url(' + poster + ')' : undefined }} />
          <span role="status">{status}</span>
        </div>
      ) : (
        <div className={s.tools}>
          <button type="button" aria-label="Увеличить" onClick={() => tools.current.zoom(0.8)}>
            <ZoomIn size={17} />
          </button>
          <button type="button" aria-label="Уменьшить" onClick={() => tools.current.zoom(1.25)}>
            <ZoomOut size={17} />
          </button>
          <button type="button" aria-label="Вернуть исходный вид" onClick={() => tools.current.reset()}>
            <RotateCcw size={17} />
          </button>
        </div>
      )}
    </div>
  );
}

type Point = { x: number; y: number };
type Entity = {
  type: string;
  vertices: Point[];
  center: Point;
  radius: number;
  startPoint: Point;
  textHeight: number;
  text: string;
};
export function Drawing({ url }: { url: string }) {
  const [objects, set] = useState<Entity[]>([]);
  const [error, fail] = useState(false);
  useEffect(() => {
    let active = true;
    Promise.all([
      import('dxf-parser'),
      fetch(url).then((r) => {
        if (!r.ok) throw Error();
        return r.text();
      }),
    ])
      .then(([{ default: Parser }, text]) => {
        const entities = new Parser().parseSync(text)?.entities as unknown as Entity[];
        if (!entities?.length || entities.some((e) => !['LINE', 'CIRCLE', 'TEXT'].includes(e.type)))
          throw Error();
        if (active) set(entities);
      })
      .catch(() => {
        if (active) fail(true);
      });
    return () => {
      active = false;
    };
  }, [url]);
  if (!objects.length)
    return (
      <p>
        {error
          ? 'Нет предварительного просмотра для этого DXF. Файл можно скачать.'
          : 'Загрузка чертежа…'}
      </p>
    );
  const pts = objects.flatMap((o) => o.vertices || [o.startPoint || o.center]).filter(Boolean);
  const xs = pts.map((p) => p.x),
    ys = pts.map((p) => p.y);
  const view = [
    Math.min(...xs) - 46,
    -Math.max(...ys) - 66,
    Math.max(...xs) - Math.min(...xs) + 110,
    Math.max(...ys) - Math.min(...ys) + 115,
  ].join(' ');
  return (
    <svg
      aria-label="Габаритный чертёж"
      viewBox={view}
      className={s.dxf}
      stroke="#183e51"
      fill="none"
      strokeWidth="1.8"
    >
      {objects.map((o, i) =>
        o.type === 'LINE' ? (
          <line
            key={i}
            x1={o.vertices[0].x}
            x2={o.vertices[1].x}
            y1={-o.vertices[0].y}
            y2={-o.vertices[1].y}
          />
        ) : o.type === 'CIRCLE' ? (
          <circle key={i} cx={o.center.x} cy={-o.center.y} r={o.radius} />
        ) : (
          <text
            key={i}
            x={o.startPoint.x}
            y={-o.startPoint.y}
            stroke="none"
            fill="#183e51"
            fontSize={o.textHeight}
          >
            {o.text}
          </text>
        ),
      )}
    </svg>
  );
}
