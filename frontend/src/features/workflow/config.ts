import type { ModelRoute, PipelineConfig } from '@/lib/types';

export const workflowConfig = {
  title: 'From collection to delivery',
  description: 'A fixed pipeline traces each event through collection, research, planning, slides, and narration. The server manages stage dependencies; nodes cannot be rewired in the browser.',
};

export const stageLabels: Array<[keyof PipelineConfig['stages'], string]> = [
  ['research', 'Research'], ['plan', 'Content plan'], ['narration', 'Narration'], ['ppt', 'PPT'],
  ['scripts', 'Scripts'], ['subtitles', 'Subtitles'], ['preview', 'Preview'], ['bundle', 'Asset bundle'],
  ['tts', 'Text to speech'], ['video', 'Video'], ['notify', 'Notifications'],
];

// Initial model-form values only; active configuration and provider presets are always loaded from the server.
export const fallbackRoute: ModelRoute = {
  provider: 'openai_compatible', base_url: 'https://api.deepseek.com', model: 'deepseek-flash',
  key_ref: 'default', mode: 'metered', input_price: 0.3, output_price: 1.2,
  json_schema: false, thinking: false,
};
