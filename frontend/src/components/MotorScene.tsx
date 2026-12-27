import { Canvas, useFrame } from "@react-three/fiber";
import { ContactShadows, OrbitControls } from "@react-three/drei";
import { useMemo, useRef } from "react";
import * as THREE from "three";
import type { Readings, Status } from "../types";
import type { Theme } from "../theme";

interface Props {
  readings: Readings | null;
  status: Status;
  theme: Theme;
}

const HOUSING_LEN = 2.2;
const HOUSING_R = 0.62;

/** Live 3D replica of the motor driven by its telemetry. */
export function MotorScene({ readings, status, theme }: Props) {
  return (
    <Canvas shadows camera={{ position: [3.4, 2.2, 3.6], fov: 38 }} dpr={[1, 2]}>
      <ambientLight intensity={0.55} />
      <directionalLight position={[4, 6, 3]} intensity={1.4} castShadow />
      <directionalLight position={[-4, 2, -3]} intensity={0.35} />
      <Motor readings={readings} status={status} theme={theme} />
      <StatusRing status={status} theme={theme} />
      <ContactShadows position={[0, -0.85, 0]} opacity={0.35} scale={7} blur={2.2} far={2} />
      <OrbitControls enablePan={false} minDistance={3} maxDistance={9} maxPolarAngle={Math.PI / 2.05} />
    </Canvas>
  );
}

function Motor({ readings, status, theme }: Props) {
  const body = useRef<THREE.Group>(null);
  const rotor = useRef<THREE.Group>(null);
  const housingMat = useRef<THREE.MeshStandardMaterial>(null);

  const baseColor = useMemo(() => new THREE.Color(theme.housing), [theme.housing]);
  const hot = useMemo(() => new THREE.Color("#e2502f"), []);
  const fins = useMemo(() => Array.from({ length: 14 }, (_, i) => -HOUSING_LEN / 2 + 0.2 + i * 0.14), []);

  useFrame((state, dt) => {
    const r = readings;
    const running = status !== "failed" && !!r && r.rpm > 0;
    // Shaft spin: scaled down from real speed so the eye can follow it.
    if (rotor.current && running) rotor.current.rotation.x += dt * Math.PI * 2 * 1.4 * (r!.rpm / 1480);
    // Vibration: shake amplitude grows with measured vibration above the healthy baseline.
    if (body.current) {
      const amp = running ? Math.max(0, r!.vibration - 2) * 0.0035 : 0;
      const t = state.clock.elapsedTime * 60;
      body.current.position.set(Math.sin(t * 1.3) * amp * 0.4, Math.sin(t) * amp, Math.cos(t * 0.9) * amp);
    }
    // Heat: housing shifts from grey towards glowing orange between 60 and 110 °C.
    if (housingMat.current && r) {
      const k = THREE.MathUtils.clamp((r.temperature - 60) / 50, 0, 1);
      housingMat.current.color.copy(baseColor).lerp(hot, k * 0.85);
      housingMat.current.emissive.copy(hot).multiplyScalar(k * k * 0.45);
    }
  });

  return (
    <group>
      {/* base plate and feet stay still */}
      <mesh position={[0, -0.8, 0]} receiveShadow castShadow>
        <boxGeometry args={[2.9, 0.1, 1.4]} />
        <meshStandardMaterial color={theme["panel-2"]} metalness={0.3} roughness={0.7} />
      </mesh>
      <group ref={body}>
        {[-0.75, 0.75].map((x) => (
          <mesh key={x} position={[x, -0.6, 0]} castShadow>
            <boxGeometry args={[0.35, 0.32, 1.05]} />
            <meshStandardMaterial color={theme.housing} metalness={0.4} roughness={0.6} />
          </mesh>
        ))}
        {/* housing with cooling fins */}
        <mesh rotation={[0, 0, Math.PI / 2]} castShadow>
          <cylinderGeometry args={[HOUSING_R, HOUSING_R, HOUSING_LEN, 48]} />
          <meshStandardMaterial ref={housingMat} color={theme.housing} metalness={0.55} roughness={0.45} />
        </mesh>
        {fins.map((x) => (
          <mesh key={x} position={[x, 0, 0]} rotation={[0, Math.PI / 2, 0]} castShadow>
            <torusGeometry args={[HOUSING_R + 0.02, 0.03, 8, 48]} />
            <meshStandardMaterial color={theme.housing} metalness={0.55} roughness={0.5} />
          </mesh>
        ))}
        {/* drive-end shield and fan cover */}
        <mesh position={[HOUSING_LEN / 2 + 0.06, 0, 0]} rotation={[0, 0, Math.PI / 2]} castShadow>
          <cylinderGeometry args={[HOUSING_R * 0.85, HOUSING_R, 0.12, 48]} />
          <meshStandardMaterial color={theme.housing} metalness={0.5} roughness={0.5} />
        </mesh>
        <mesh position={[-HOUSING_LEN / 2 - 0.2, 0, 0]} rotation={[0, 0, Math.PI / 2]} castShadow>
          <cylinderGeometry args={[HOUSING_R + 0.04, HOUSING_R + 0.04, 0.4, 48]} />
          <meshStandardMaterial color={theme["ink-2"]} metalness={0.3} roughness={0.6} />
        </mesh>
        {/* terminal box */}
        <mesh position={[0.2, HOUSING_R + 0.12, 0]} castShadow>
          <boxGeometry args={[0.55, 0.28, 0.5]} />
          <meshStandardMaterial color={theme.housing} metalness={0.45} roughness={0.55} />
        </mesh>
        {/* rotating shaft with coupling; the accent stripe makes rotation visible */}
        <group ref={rotor} position={[HOUSING_LEN / 2 + 0.12, 0, 0]}>
          <mesh position={[0.3, 0, 0]} rotation={[0, 0, Math.PI / 2]} castShadow>
            <cylinderGeometry args={[0.09, 0.09, 0.6, 24]} />
            <meshStandardMaterial color="#c9ced0" metalness={0.9} roughness={0.25} />
          </mesh>
          <mesh position={[0.66, 0, 0]} rotation={[0, 0, Math.PI / 2]} castShadow>
            <cylinderGeometry args={[0.3, 0.3, 0.16, 32]} />
            <meshStandardMaterial color={theme["ink-2"]} metalness={0.6} roughness={0.4} />
          </mesh>
          <mesh position={[0.745, 0.18, 0]}>
            <boxGeometry args={[0.02, 0.2, 0.07]} />
            <meshStandardMaterial color={theme.accent} />
          </mesh>
        </group>
      </group>
    </group>
  );
}

function StatusRing({ status, theme }: { status: Status; theme: Theme }) {
  const ref = useRef<THREE.MeshBasicMaterial>(null);
  const alarm = status === "critical" || status === "failed";
  const color = alarm ? theme.critical : status === "warning" ? theme.warning : theme.line;
  useFrame((state) => {
    // Unacknowledged-alarm convention: critical states pulse, everything else is steady.
    if (ref.current) ref.current.opacity = alarm ? 0.55 + 0.45 * Math.sin(state.clock.elapsedTime * 5) : 0.9;
  });
  return (
    <mesh position={[0, -0.848, 0]} rotation={[-Math.PI / 2, 0, 0]}>
      <ringGeometry args={[1.75, 1.88, 96]} />
      <meshBasicMaterial ref={ref} color={color} transparent />
    </mesh>
  );
}
