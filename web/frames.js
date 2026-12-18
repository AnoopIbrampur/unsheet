// Sample only the video selected in the recording panel, using the browser's decoder.
export async function sampleFrames(source) {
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
  try {
    const ready = waitFor('loadeddata');
    video.src = source;
    await ready;
    if (!Number.isFinite(video.duration) || !video.videoWidth) throw new Error('Video duration unavailable.');
    const canvas = document.createElement('canvas');
    const scale = Math.min(1, 960/video.videoWidth, 640/video.videoHeight);
    canvas.width = Math.round(video.videoWidth*scale);
    canvas.height = Math.round(video.videoHeight*scale);
    const context = canvas.getContext('2d');
    const count = Math.min(8, Math.max(1, Math.ceil(video.duration/2.5)));
    const frames = [];
    for (let i=0; i<count; i++) {
      const seek = waitFor('seeked');
      video.currentTime = video.duration * (i+0.5)/count;
      await seek;
      context.drawImage(video,0,0,canvas.width,canvas.height);
      frames.push({time:video.currentTime, image:canvas.toDataURL('image/jpeg',0.86).split(',')[1]});
    }
    return frames;
  } finally {
    video.removeAttribute('src');
    video.load();
  }
}
