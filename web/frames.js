// Sample visual changes in the selected recording with the browser's decoder.
const MAX_PROBES = 48;
const MAX_FRAMES = 8;
const SIGNIFICANT_CHANGE = 0.003;
const OCR_FRAMES = 24;
const OCR_PROBES = 192;
const OCR_PAYLOAD = 11900000; // Leave space for JSON and bindings in a 12 MB request.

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

// A short edit in Excel's formula bar can affect less than 0.1% of the screen.
// Count high-contrast changes in small tiles along the formula bar and right-hand field pane.
function spreadsheetDistance(left, right, width) {
  const tilesAcross = Math.ceil(width/32);
  const band = Math.ceil(left.length/4 * 0.42 / width);
  const tiles = new Uint16Array(tilesAcross * Math.ceil(left.length/(4*width*16)));
  let topPeak = 0, sidePeak = 0, changed = 0;
  for (let row = 0; row < left.length/(4*width); row++) {
    for (let col = 0; col < width; col++) {
      const i = (row*width + col)*4;
      const delta = Math.max(Math.abs(left[i]-right[i]), Math.abs(left[i+1]-right[i+1]),
        Math.abs(left[i+2]-right[i+2]));
      if (delta < 30) continue;
      changed++;
      if ((row < band || col >= width*0.6) && delta >= 48) {
        const tile = (row>>4)*tilesAcross + (col>>5);
        const count = ++tiles[tile];
        if (row < band) topPeak = Math.max(topPeak,count);
        else sidePeak = Math.max(sidePeak,count);
      }
    }
  }
  const ratio = changed/(left.length/4);
  // A cursor or progress marker can affect a single tile. Require more
  // changed pixels in the lower pane than for a one-character formula edit.
  const peak = Math.max(topPeak, sidePeak >= 64 ? sidePeak : 0);
  if (ratio < SIGNIFICANT_CHANGE && peak < 16) return 0;
  // Cap the influence of a full-screen scroll so brief dialog edits can compete.
  return Math.min(0.1, ratio) + (peak >= 16 ? 0.05 : 0);
}

// Retain one reference thumbnail at a time, even on a ten-minute video.
function sampler(fast, width) {
  const segments = [];
  let reference;
  function add({time,pixels}) {
    const change = !reference ? 1 : fast ? spreadsheetDistance(reference,pixels,width)
      : visualDistance(reference,pixels);
    if (fast ? change > 0 : change >= SIGNIFICANT_CHANGE) {
      reference = pixels;
      segments.push({times:[time],change});
    } else {
      segments.at(-1).times.push(time);
    }
  }
  function choose() {
    const limit = fast ? OCR_FRAMES : MAX_FRAMES;
    let selected = segments;
    if (segments.length > limit) {
      const middle = segments.slice(1,-1);
      const ranked = middle.sort((a,b)=>score(b)-score(a) || a.times[0]-b.times[0]);
      const keep = new Set([segments[0],segments.at(-1)]);
      if (fast) {
        // Spread half the slots across the clip before taking the strongest changes.
        const bins = Math.floor(limit/2);
        const occupied = new Set();
        const start = segments[0].times[0];
        const span = segments.at(-1).times.at(-1)-start;
        for (const item of ranked) {
          const bin = Math.floor((item.times[0]-start)/span*bins);
          if (!occupied.has(bin)) keep.add(item);
          occupied.add(bin);
        }
      }
      for (const item of ranked) {
        if (keep.size >= limit) break;
        keep.add(item);
      }
      selected = segments.filter(item=>keep.has(item));
    }
    return selected.map(({times})=>times[Math.floor((times.length-1)/2)]);
  }
  return {add,choose};
}

function score(segment) {
  return segment.change * (1 + Math.log(segment.times.length));
}

export function selectFrameTimes(probes, {fast=false, width}={}) {
  const selection = sampler(fast,width);
  for (const probe of probes) selection.add(probe);
  return selection.choose();
}

function encodeFrame(video, image, context, budget, region) {
  const {width,height} = image;
  // Prefer native text resolution. Only resize if JPEG quality alone cannot fit.
  for (const scale of [1,0.88,0.72,0.5,0.32]) {
    if (scale !== 1) {
      image.width = Math.max(1, Math.round(width*scale));
      image.height = Math.max(1, Math.round(height*scale));
    }
    context.drawImage(video, ...region, 0, 0, image.width, image.height);
    for (const quality of [0.9,0.74,0.56,0.46]) {
      const data = image.toDataURL('image/jpeg',quality).split(',')[1];
      if (data && data.length <= budget) {
        if (scale !== 1) {image.width = width; image.height = height;}
        return data;
      }
    }
  }
  throw new Error('Frame too large. Try cropping to the spreadsheet window.');
}

export async function sampleFrames(source, point=null, {fast=false,area="full",start=0,end=null}={}) {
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
    const w=video.videoWidth, h=video.videoHeight;
    const region=({
      full:[0,0,w,h], left:[0,0,w/2,h], right:[w/2,0,w/2,h],
      top:[0,0,w,h/2], upperLeft:[0,0,w/2,h/2],
    })[area];
    const [, ,width,height]=region;
    const finish=Math.min(video.duration,end??video.duration);
    if (point===null && !(start>=0 && finish>start)) throw new Error('Choose a time range within the recording.');
    const span=finish-start;
    const scale = Math.min(1, (fast ? 1920 : 960)/width, (fast ? 1200 : 640)/height);
    const image = canvas(Math.max(1, Math.round(width*scale)), Math.max(1, Math.round(height*scale)));
    const imageContext = image.getContext('2d');
    const thumbScale = (fast ? 512 : 256)/Math.max(width,height);
    const thumb = canvas(Math.max(1, Math.round(width*thumbScale)),
      Math.max(1, Math.round(height*thumbScale)));
    const probeContext = thumb.getContext('2d', {willReadFrequently: true});
    const count = point !== null ? 0 : Math.min(fast ? OCR_PROBES : MAX_PROBES, Math.max(1, Math.ceil(span/0.35)));
    const selection = sampler(fast, thumb.width);
    for (let i = 0; i < count; i++) {
      const time = start + span * (i+0.5)/count;
      await seek(time);
      probeContext.drawImage(video, ...region, 0, 0, thumb.width, thumb.height);
      selection.add({time, pixels: probeContext.getImageData(0, 0, thumb.width, thumb.height).data});
    }
    const frames = [];
    let times = point !== null ? [point] : selection.choose();
    if (fast && point === null && span >= 1) {
      // Always inspect the end, even if the change detector missed the last edit.
      const tail = [finish - Math.min(.52, span*.35), finish - Math.min(.12,span*.08)];
      times = [start+Math.min(.2,span*.12), ...times.slice(1,-1).filter(t=>t>start+.32 && t<tail[0]-.12)
        .slice(0,OCR_FRAMES-3), ...tail];
    }
    let available = OCR_PAYLOAD;
    for (const time of times) {
      await seek(time);
      if (fast) {
        const budget = Math.min(800000, Math.floor(available/(times.length-frames.length)));
        const data = encodeFrame(video,image,imageContext,budget,region);
        available -= data.length;
        frames.push({time,image:data});
        continue;
      }
      imageContext.drawImage(video, ...region, 0, 0, image.width, image.height);
      frames.push({time, image:image.toDataURL('image/jpeg',0.86).split(',')[1]});
    }
    return frames;
  } finally {
    video.removeAttribute('src');
    video.load();
  }
}
