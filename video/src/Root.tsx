import { Composition } from 'remotion';
import { FPS, TOTAL_FRAMES, WeeklyStats } from './WeeklyStats';

export const Root = () => (
	<Composition
		id="WeeklyStats"
		component={WeeklyStats}
		durationInFrames={TOTAL_FRAMES}
		fps={FPS}
		width={1920}
		height={1080}
	/>
);
