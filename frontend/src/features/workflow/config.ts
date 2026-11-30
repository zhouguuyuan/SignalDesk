import type { ModelRoute, PipelineConfig } from '@/lib/types';

export const workflowConfig = {
  title: '从采集到交付',
  description: '固定链路让每个事件从采集、研究、计划到 PPT 与口播都有迹可循。节点依赖由服务端维护，前端不支持自由连线。',
};

export const stageLabels: Array<[keyof PipelineConfig['stages'], string]> = [
  ['research', '研究'], ['plan', '内容计划'], ['narration', '口播'], ['ppt', 'PPT'],
  ['scripts', '脚本'], ['subtitles', '字幕'], ['preview', '预览'], ['bundle', '素材包'],
  ['tts', '语音合成'], ['video', '视频'], ['notify', '通知'],
];

// 仅作模型表单的初始值；活动配置和供应商预设始终由服务端读取。
export const fallbackRoute: ModelRoute = {
  provider: 'openai_compatible', base_url: 'https://api.deepseek.com', model: 'deepseek-flash',
  key_ref: 'default', mode: 'metered', input_price: 0.3, output_price: 1.2,
  json_schema: false, thinking: false,
};
