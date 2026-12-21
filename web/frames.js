// Sample visual changes in the selected recording with the browser's decoder.
const MAX_PROBES = 48;
const MAX_FRAMES = 8;
const SIGNIFICANT_CHANGE = 0.003;

function visualDistance(left, right) {
  let changed = 0;
  for (let i = 0; i < left.length; i += 4) {
    const delta = Math.max(
      Math.abs(left[i] - right[i]), Math.abs(left[i+1] - right[i+1]),
      Math.abs(left[i+2] - right[i+2]),
    );
    if (delta >= 24) changed++;
  }
  return changed / (left.length / 4);
}

export function selectFrameTimes(probes) {
  if (!probes.length) return [];
  const segments = [{first: 0, last: 0, change: 0}];
  for (let index = 1; index < probes.length; index++) {
    const active = segments.at(-1);
    const change = visualDistance(probes[active.first].pixels, probes[index].pixels);
    if (change >= SIGNIFICANT_CHANGE) {
      segments.push({first: index, last: index, change});
    } else {
      active.last = index;
    }
  }
  const selected = segments.length <= MAX_FRAMES ? segments : [
    segments[0],
    ...segments.slice(1, -1).sort((left, right) => (
      score(right) - score(left) || left.first - right.first
    )).slice(0, MAX_FRAMES-2),
    segments.at(-1),
  ].sort((left, right) => left.first - right.first);
  return selected.map(segment => probes[Math.floor((segment.first + segment.last) / 2)].time);
}

function score(segment) {
  return segment.change * (1 + Math.log1p(segment.last - segment.first));
}

export async function sampleFrames(source, point=null) {
  const video = document.createElement('video');
  video.muted = true;
  video.preload = 'auto';
  function waitFor(event) {
    return new Promise((resolve, reject) => {
      const controller = new AbortController();
      const timer = setTimeout(fail, 10000);
      function finish() {
        clearTimeout(timer);
        controller.abort();
      }
      function fail() {
        finish();
        reject(new Error('Could not decode the recording. Try an MP4 with H.264 video.'));
      }
      video.addEventListener(event, () => { finish(); resolve(); }, {signal:controller.signal});
      video.addEventListener('error', fail, {signal:controller.signal});
    });
  }
  async function seek(time) {
    if (Math.abs(video.currentTime - time) < 0.000001) return;
    const settled = waitFor('seeked');
    video.currentTime = time;
    await settled;
  }
  function canvas(width, height) {
    const surface = document.createElement('canvas');
    surface.width = width;
    surface.height = height;
    return surface;
  }
  try {
    const ready = waitFor('loadeddata');
    video.src = source;
    await ready;
    if (!Number.isFinite(video.duration) || video.duration <= 0 || !video.videoWidth) {
      throw new Error('Video duration unavailable.');
    }
    const scale = Math.min(1, 960/video.videoWidth, 640/video.videoHeight);
    const image = canvas(Math.round(video.videoWidth*scale), Math.round(video.videoHeight*scale));
    const imageContext = image.getContext('2d');
    const thumbScale = Math.min(256/video.videoWidth, 256/video.videoHeight);
    const thumb = canvas(Math.max(1, Math.round(video.videoWidth*thumbScale)),
      Math.max(1, Math.round(video.videoHeight*thumbScale)));
    const probeContext = thumb.getContext('2d', {willReadFrequently: true});
    const count = point !== null ? 0 : Math.min(MAX_PROBES, Math.max(1, Math.ceil(video.duration/0.35)));
    const probes = [];
    for (let i = 0; i < count; i++) {
      const time = video.duration * (i+0.5)/count;
      await seek(time);
      probeContext.drawImage(video, 0, 0, thumb.width, thumb.height);
      probes.push({time, pixels: probeContext.getImageData(0, 0, thumb.width, thumb.height).data});
    }
    const frames = [];
    for (const time of point !== null ? [point] : selectFrameTimes(probes)) {
      await seek(time);
      imageContext.drawImage(video, 0, 0, image.width, image.height);
      frames.push({time, image:image.toDataURL('image/jpeg',0.86).split(',')[1]});
    }
    return frames;
  } finally {
    video.removeAttribute('src');
    video.load();
  }
}
