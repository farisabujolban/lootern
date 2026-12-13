// Adapted from the ElevenLabs UI orb. See orb-shaders.ts and public/assets/elevenlabs-ui-license.txt.
import { Canvas, useFrame, useLoader } from '@react-three/fiber'
import { useEffect, useMemo, useRef } from 'react'
import { Color, RepeatWrapping, TextureLoader, Uniform } from 'three'
import type { ShaderMaterial } from 'three'
import noiseUrl from './perlin-noise.png'
import { fragmentShader, vertexShader } from './orb-shaders'

export type AgentState = 'listening' | 'thinking' | 'talking' | null

function Scene({ state }: { state: AgentState }) {
    const material = useRef<ShaderMaterial>(null)
    const noise = useLoader(TextureLoader, noiseUrl)

    const texture = useMemo(() => {
        const repeated = noise.clone()
        repeated.wrapS = RepeatWrapping
        repeated.wrapT = RepeatWrapping
        repeated.needsUpdate = true

        return repeated
    }, [noise])

    useEffect(() => () => texture.dispose(), [texture])

    const uniforms = useMemo(
        () => ({
            uColor1: new Uniform(new Color('#FFE2A0')),
            uColor2: new Uniform(new Color('#D58A19')),
            uOffsets: {
                value: new Float32Array([0.7, 4.6, 2.4, 5.1, 1.3, 3.8, 6.1]),
            },
            uPerlinTexture: new Uniform(texture),
            uTime: new Uniform(0),
            uAnimation: new Uniform(0.1),
            uInverted: new Uniform(1),
            uInputVolume: new Uniform(0),
            uOutputVolume: new Uniform(0),
            uOpacity: new Uniform(0),
        }),
        [texture],
    )

    useFrame((_, delta) => {
        // SAFETY: The shader material receives the uniforms defined in this scene.
        const activeUniforms = material.current?.uniforms as
            typeof uniforms | undefined

        if (!activeUniforms) return

        activeUniforms.uTime.value += delta * 0.5
        activeUniforms.uOpacity.value = Math.min(
            1,
            activeUniforms.uOpacity.value + delta * 2,
        )

        const time = activeUniforms.uTime.value * 2
        let input = 0
        let output = 0.3

        switch (state) {
            case 'listening':
                input = 0.55 + Math.sin(time * 3.2) * 0.35
                output = 0.45
                break
            case 'talking':
                input = 0.65 + Math.sin(time * 4.8) * 0.22
                output = 0.75 + Math.sin(time * 3.6) * 0.22
                break
            case 'thinking':
                input = 0.38 + 0.07 * Math.sin(time * 0.7)
                output = 0.48 + 0.12 * Math.sin(time * 1.05 + 0.6)
                break
        }

        activeUniforms.uInputVolume.value +=
            (input - activeUniforms.uInputVolume.value) * 0.2
        activeUniforms.uOutputVolume.value +=
            (output - activeUniforms.uOutputVolume.value) * 0.2

        const speed =
            0.1 + (1 - (activeUniforms.uOutputVolume.value - 1) ** 2) * 0.9

        activeUniforms.uAnimation.value += delta * speed
    })

    return (
        <mesh>
            <circleGeometry args={[3.5, 64]} />
            <shaderMaterial
                ref={material}
                uniforms={uniforms}
                fragmentShader={fragmentShader}
                vertexShader={vertexShader}
                transparent
            />
        </mesh>
    )
}

export default function Orb({ state }: { state: AgentState }) {
    return (
        <Canvas gl={{ alpha: true, antialias: true }} dpr={[1, 2]}>
            <Scene state={state} />
        </Canvas>
    )
}
