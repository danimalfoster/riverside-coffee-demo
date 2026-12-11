// The weekly stats video. Numbers come from public/week.json (built by build_data.py through the
// MCP server); the words come from script.json (written by Claude, numbers only as {tokens}); the
// voiceover comes from public/audio (build_audio.py reads the same captions out loud).
import React from 'react';
import { loadFont } from '@remotion/google-fonts/Inter';
import { AbsoluteFill, Easing, Html5Audio, interpolate, Sequence, spring, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import script from '../script.json';
import week from '../public/week.json';
import audio from '../public/audio/audio.json';

export const FPS = 30;

const SCENE_IDS = ['title', 'kpis', 'trend', 'stores', 'categories', 'rush', 'outro'] as const;
type SceneId = (typeof SCENE_IDS)[number];

const LEAD = 12; // frames of quiet at the start of each scene, so the chart starts moving first
const GAP = 12; // frames of quiet after each line

// Each caption stays up as long as its voiceover clip, plus a short pause.
const SCENES = SCENE_IDS.map((id) => {
	const clips = audio.clips[id].map((c) => ({ file: c.file, frames: Math.ceil(c.seconds * FPS) + GAP }));
	const tail = id === 'outro' ? FPS : 0; // hold the last card for a second
	return { id, clips, frames: LEAD + clips.reduce((n, c) => n + c.frames, 0) + tail };
});

export const TOTAL_FRAMES = SCENES.reduce((n, s) => n + s.frames, 0);

const MUSIC_VOLUME = 0.12; // quiet enough to sit under the voice
const MUSIC_FADE = 2 * FPS;
const musicVolume = (frame: number) =>
	MUSIC_VOLUME *
	interpolate(frame, [0, FPS, TOTAL_FRAMES - MUSIC_FADE, TOTAL_FRAMES], [0, 1, 1, 0], {
		extrapolateLeft: 'clamp',
		extrapolateRight: 'clamp',
	});

const C = {
	bg: '#f6f3ee',
	card: '#ffffff',
	ink: '#1f2328',
	muted: '#646a73',
	line: '#e3ddd3',
	accent: '#2a5f9e',
	soft: '#b9cce3',
	up: '#1a7f37',
	down: '#b42318',
};
// Inter comes from Google Fonts at render time, so a Linux machine draws the same text as Windows.
const { fontFamily: INTER } = loadFont('normal', { weights: ['400', '500', '600', '700', '800'], subsets: ['latin'] });
const FONT = `${INTER}, "Segoe UI", Arial, sans-serif`;

const tokens = week.tokens as Record<string, string>;
const fill = (caption: string) => caption.replace(/\{([a-z_]+)\}/g, (_, key: string) => tokens[key]);
const sign = (text: string) => (text.startsWith('-') ? C.down : text.startsWith('+') ? C.up : C.muted);

// ------------------------------------------------------------------ shared pieces

const useEnter = (delay = 0) => {
	const frame = useCurrentFrame();
	const { fps } = useVideoConfig();
	return spring({ frame: frame - delay, fps, config: { damping: 200 } });
};

const Heading: React.FC<{ kicker: string; title: string }> = ({ kicker, title }) => {
	const p = useEnter();
	return (
		<div style={{ opacity: p, transform: `translateY(${(1 - p) * 20}px)`, marginBottom: 40 }}>
			<div style={{ fontSize: 26, letterSpacing: 4, textTransform: 'uppercase', color: C.muted, fontWeight: 600 }}>
				{kicker}
			</div>
			<div style={{ fontSize: 64, fontWeight: 700, color: C.ink, marginTop: 6 }}>{title}</div>
		</div>
	);
};

const Captions: React.FC<{ lines: string[]; frames: number[] }> = ({ lines, frames }) => {
	const frame = useCurrentFrame() - LEAD;
	let i = 0;
	let start = 0;
	while (i < lines.length - 1 && frame >= start + frames[i]) {
		start += frames[i];
		i += 1;
	}
	const each = frames[i];
	const local = frame - start;
	const opacity = interpolate(local, [0, 8, each - 6, each], [0, 1, 1, i === lines.length - 1 ? 1 : 0], {
		extrapolateLeft: 'clamp',
		extrapolateRight: 'clamp',
	});
	return (
		<div
			style={{
				position: 'absolute',
				left: 120,
				right: 120,
				bottom: 56,
				background: C.ink,
				color: '#fff',
				borderRadius: 18,
				padding: '26px 40px',
				fontSize: 40,
				lineHeight: 1.3,
				opacity,
			}}
		>
			{fill(lines[i])}
		</div>
	);
};

const Stage: React.FC<{ children: React.ReactNode }> = ({ children }) => (
	<div style={{ position: 'absolute', left: 120, right: 120, top: 80, bottom: 240 }}>{children}</div>
);

// ------------------------------------------------------------------ scenes

const Title = () => {
	const p = useEnter(5);
	const q = useEnter(20);
	return (
		<AbsoluteFill style={{ justifyContent: 'center', paddingLeft: 160, paddingBottom: 160 }}>
			<div style={{ opacity: p, transform: `translateY(${(1 - p) * 30}px)` }}>
				<div style={{ fontSize: 30, letterSpacing: 5, textTransform: 'uppercase', color: C.accent, fontWeight: 700 }}>
					Weekly sales in a minute
				</div>
				<div style={{ fontSize: 120, fontWeight: 800, color: C.ink, margin: '12px 0' }}>Riverside Coffee Co.</div>
			</div>
			<div style={{ opacity: q, fontSize: 48, color: C.muted }}>
				Week of {tokens.week_label} · <span style={{ fontSize: 36 }}>All data is fake</span>
			</div>
		</AbsoluteFill>
	);
};

const countText = (kpi: (typeof week.kpis)[number], progress: number) => {
	// The final frame shows the exact text from build_data.py, never a number formatted here.
	if (progress >= 0.999) return kpi.text;
	const v = kpi.value * progress;
	if (kpi.format === 'money') return `$${Math.round(v).toLocaleString('en-US')}`;
	if (kpi.format === 'ticket') return `$${v.toFixed(2)}`;
	return Math.round(v).toLocaleString('en-US');
};

const Kpis = () => {
	const frame = useCurrentFrame();
	return (
		<Stage>
			<Heading kicker="The headline numbers" title="How the week went" />
			<div style={{ display: 'flex', gap: 40 }}>
				{week.kpis.map((kpi, i) => {
					// Counters finish within about a second, so the caption and the card agree quickly.
					const start = 4 + i * 6;
					const progress = interpolate(frame, [start, start + 28], [0, 1], {
						extrapolateLeft: 'clamp',
						extrapolateRight: 'clamp',
						easing: Easing.out(Easing.cubic),
					});
					const deltaIn = interpolate(frame, [start + 28, start + 40], [0, 1], {
						extrapolateLeft: 'clamp',
						extrapolateRight: 'clamp',
					});
					return (
						<div
							key={kpi.label}
							style={{
								flex: 1,
								background: C.card,
								border: `2px solid ${C.line}`,
								borderRadius: 24,
								padding: '40px 44px',
								opacity: interpolate(frame, [start - 4, start + 4], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }),
							}}
						>
							<div style={{ fontSize: 32, color: C.muted, fontWeight: 600 }}>{kpi.label}</div>
							<div style={{ fontSize: 96, fontWeight: 800, color: C.ink, margin: '10px 0 18px', fontVariantNumeric: 'tabular-nums' }}>
								{countText(kpi, progress)}
							</div>
							{kpi.deltas.map((d) => (
								<div key={d} style={{ fontSize: 32, color: sign(d), fontWeight: 600, opacity: deltaIn }}>
									{d}
								</div>
							))}
						</div>
					);
				})}
			</div>
		</Stage>
	);
};

const Trend = () => {
	const frame = useCurrentFrame();
	const max = Math.max(...week.trend.map((t) => t.revenue));
	// Bars start at zero, so the chart shows the real size of the change.
	const W = 1680;
	const H = 520;
	const gap = 22;
	const bw = (W - gap * (week.trend.length - 1)) / week.trend.length;
	return (
		<Stage>
			<Heading kicker={`Last ${tokens.trend_weeks} weeks`} title="Net revenue by week" />
			<svg width={W} height={H + 60}>
				{week.trend.map((t, i) => {
					const last = i === week.trend.length - 1;
					const grow = interpolate(frame, [10 + i * 4, 40 + i * 4], [0, 1], {
						extrapolateLeft: 'clamp',
						extrapolateRight: 'clamp',
						easing: Easing.out(Easing.cubic),
					});
					const h = (t.revenue / max) * (H - 60) * grow;
					const x = i * (bw + gap);
					return (
						<g key={t.week}>
							<rect x={x} y={H - h} width={bw} height={h} rx={8} fill={last ? C.accent : C.soft} />
							{i === 0 && (
								<text x={x + bw / 2} y={H - h - 18} fontSize={34} fontWeight={700} fill={C.muted} textAnchor="middle" fontFamily={FONT} opacity={grow}>
									{tokens.trend_start_revenue}
								</text>
							)}
							{(i % 2 === 0 || last) && (
								<text x={x + bw / 2} y={H + 44} fontSize={26} fill={C.muted} textAnchor="middle" fontFamily={FONT}>
									{t.label}
								</text>
							)}
							{last && (
								<text x={x + bw / 2} y={H - h - 18} fontSize={34} fontWeight={700} fill={C.ink} textAnchor="middle" fontFamily={FONT} opacity={grow}>
									{tokens.revenue_short}
								</text>
							)}
						</g>
					);
				})}
			</svg>
		</Stage>
	);
};

const Stores = () => {
	const frame = useCurrentFrame();
	const maxAbs = Math.max(...week.stores.map((s) => Math.abs(s.change)));
	const half = 560;
	const rowH = 36;
	return (
		<Stage>
			<Heading kicker="Stores" title="Change from the week before" />
			<div style={{ position: 'relative' }}>
				{week.stores.map((s, i) => {
					const edge = i === 0 || i === week.stores.length - 1;
					const grow = interpolate(frame, [10 + i * 3, 35 + i * 3], [0, 1], {
						extrapolateLeft: 'clamp',
						extrapolateRight: 'clamp',
						easing: Easing.out(Easing.cubic),
					});
					const w = (Math.abs(s.change) / maxAbs) * half * grow;
					const up = s.change >= 0;
					return (
						<div key={s.store} style={{ display: 'flex', alignItems: 'center', height: rowH, fontSize: 25 }}>
							<div style={{ width: 300, textAlign: 'right', paddingRight: 24, color: edge ? C.ink : C.muted, fontWeight: edge ? 700 : 400 }}>
								{s.store}
							</div>
							<div style={{ position: 'relative', width: half * 2, height: rowH - 10 }}>
								<div style={{ position: 'absolute', left: half, top: -6, bottom: -6, width: 2, background: C.line }} />
								<div
									style={{
										position: 'absolute',
										top: 0,
										height: '100%',
										borderRadius: 6,
										left: up ? half : half - w,
										width: w,
										background: up ? C.up : C.down,
										opacity: edge ? 1 : 0.45,
									}}
								/>
							</div>
							<div style={{ paddingLeft: 24, color: sign(s.text), fontWeight: edge ? 700 : 400, opacity: grow }}>{s.text}</div>
						</div>
					);
				})}
			</div>
		</Stage>
	);
};

const Categories = () => {
	const frame = useCurrentFrame();
	const maxShare = Math.max(...week.categories.map((c) => c.share));
	return (
		<Stage>
			<Heading kicker="What sold" title="Share of revenue by category" />
			{week.categories.map((c, i) => {
				const mover = c.category === tokens.mover_category;
				const grow = interpolate(frame, [10 + i * 5, 40 + i * 5], [0, 1], {
					extrapolateLeft: 'clamp',
					extrapolateRight: 'clamp',
					easing: Easing.out(Easing.cubic),
				});
				return (
					<div key={c.category} style={{ display: 'flex', alignItems: 'center', height: 74, fontSize: 34 }}>
						<div style={{ width: 300, color: C.ink, fontWeight: mover ? 700 : 500 }}>{c.category}</div>
						<div style={{ width: 1000 }}>
							<div
								style={{
									height: 44,
									borderRadius: 8,
									width: (c.share / maxShare) * 1000 * grow,
									background: mover ? C.accent : C.soft,
								}}
							/>
						</div>
						<div style={{ width: 140, paddingLeft: 24, color: C.ink, fontWeight: 600, opacity: grow }}>
							{c.share_text}
						</div>
						<div style={{ paddingLeft: 10, color: sign(c.text), fontWeight: mover ? 700 : 400, opacity: grow }}>{c.text}</div>
					</div>
				);
			})}
		</Stage>
	);
};

const Rush = () => {
	const frame = useCurrentFrame();
	const max = Math.max(...week.hours.map((h) => h.orders));
	const W = 1680;
	const H = 520;
	const gap = 18;
	const bw = (W - gap * (week.hours.length - 1)) / week.hours.length;
	return (
		<Stage>
			<Heading kicker="When orders came in" title="Orders by hour" />
			<svg width={W} height={H + 60}>
				{week.hours.map((h, i) => {
					const grow = interpolate(frame, [10 + i * 3, 35 + i * 3], [0, 1], {
						extrapolateLeft: 'clamp',
						extrapolateRight: 'clamp',
						easing: Easing.out(Easing.cubic),
					});
					const bh = (h.orders / max) * (H - 20) * grow;
					const x = i * (bw + gap);
					return (
						<g key={h.hour}>
							<rect x={x} y={H - bh} width={bw} height={bh} rx={8} fill={h.rush ? C.accent : C.soft} />
							<text x={x + bw / 2} y={H + 44} fontSize={24} fill={h.rush ? C.ink : C.muted} fontWeight={h.rush ? 700 : 400} textAnchor="middle" fontFamily={FONT}>
								{h.label.replace(' a.m.', 'a').replace(' p.m.', 'p')}
							</text>
						</g>
					);
				})}
			</svg>
		</Stage>
	);
};

const Outro = () => {
	const p = useEnter(5);
	return (
		<AbsoluteFill style={{ justifyContent: 'center', alignItems: 'center', paddingBottom: 200, opacity: p }}>
			<div style={{ fontSize: 30, letterSpacing: 5, textTransform: 'uppercase', color: C.accent, fontWeight: 700 }}>
				Built with Claude and an MCP server
			</div>
			<div style={{ fontSize: 64, fontWeight: 800, color: C.ink, margin: '18px 0' }}>louisvilledataguy.com/demo</div>
			<div style={{ fontSize: 34, color: C.muted }}>Snowflake · dbt · Remotion · all data is fake</div>
		</AbsoluteFill>
	);
};

const VIEWS: Record<SceneId, React.FC> = {
	title: Title,
	kpis: Kpis,
	trend: Trend,
	stores: Stores,
	categories: Categories,
	rush: Rush,
	outro: Outro,
};

// ------------------------------------------------------------------ the video

export const WeeklyStats = () => {
	let from = 0;
	return (
		<AbsoluteFill style={{ background: C.bg, fontFamily: FONT }}>
			{audio.music && <Html5Audio src={staticFile(audio.music)} volume={musicVolume} loop />}
			{SCENES.map((s) => {
				const View = VIEWS[s.id];
				let clipFrom = LEAD;
				const seq = (
					<Sequence key={s.id} from={from} durationInFrames={s.frames}>
						<View />
						<Captions lines={script.scenes[s.id]} frames={s.clips.map((c) => c.frames)} />
						{s.clips.map((c) => {
							const el = (
								<Sequence key={c.file} from={clipFrom} durationInFrames={c.frames}>
									<Html5Audio src={staticFile(c.file)} />
								</Sequence>
							);
							clipFrom += c.frames;
							return el;
						})}
					</Sequence>
				);
				from += s.frames;
				return seq;
			})}
		</AbsoluteFill>
	);
};
