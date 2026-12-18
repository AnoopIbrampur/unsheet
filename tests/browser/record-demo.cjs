/* Create a synthetic screen recording with a canvas spreadsheet, without screen capture. */
const fs = require('node:fs/promises')
const path = require('node:path')
const { chromium } = require('playwright')

async function record() {
  const browser = await chromium.launch({ executablePath: process.env.UNSHEET_CHROME_PATH || undefined })
  try {
    const page = await browser.newPage()
    const recording = await page.evaluate(async () => {
      const canvas = document.createElement('canvas')
      canvas.width = 960
      canvas.height = 540
      document.body.append(canvas)
      const draw = canvas.getContext('2d')
      const source = [
        ['TX-001', 'Completed', 'West', '$148.00'],
        ['TX-002', 'Cancelled', 'Midwest', '$83.00'],
        ['TX-003', 'Completed', 'Northeast', '$220.00'],
        ['TX-001', 'Completed', 'West', '$148.00'],
        ['TX-004', 'Completed', 'West', '$72.00'],
        ['TX-005', 'Completed', 'Midwest', '$114.00'],
      ]
      const scenes = [
        { title: 'Weekly sales report', subtitle: 'Start with the exported transactions', rows: source },
        { title: 'Remove duplicate transactions', subtitle: 'Keep the first row for each transaction ID', rows: source.filter((_, i) => i !== 3) },
        { title: 'Exclude cancelled orders', subtitle: 'Filter the status column', rows: source.filter((_, i) => i !== 1 && i !== 3) },
        { title: 'Total revenue by region', subtitle: 'Group the remaining transactions by region', rows: [
          ['Northeast', '$220.00'], ['West', '$220.00'], ['Midwest', '$114.00'],
        ] },
      ]
      const palettes = { background: '#f3f7f5', ink: '#17322b', accent: '#107157', muted: '#4e7167', line: '#d4e4de' }
      function text(label, x, y, font, color = palettes.ink) {
        draw.font = font
        draw.fillStyle = color
        draw.fillText(label, x, y)
      }
      function frame(index, seconds) {
        const { title, subtitle, rows } = scenes[index]
        draw.fillStyle = palettes.background
        draw.fillRect(0, 0, 960, 540)
        text('UNSHEET  /  SYNTHETIC DEMONSTRATION', 48, 52, '600 13px sans-serif', palettes.accent)
        text(title, 48, 104, '700 33px sans-serif')
        text(subtitle, 48, 136, '17px sans-serif', palettes.muted)
        const headings = index === 3 ? ['Region', 'Revenue'] : ['Transaction ID', 'Status', 'Region', 'Revenue']
        const width = 864 / headings.length
        draw.fillStyle = '#dcece5'
        draw.fillRect(48, 170, 864, 40)
        headings.forEach((heading, column) => text(heading, 64 + column * width, 195, '600 15px sans-serif'))
        rows.forEach((row, rowIndex) => {
          const y = 210 + rowIndex * 38
          draw.fillStyle = rowIndex % 2 ? '#f8fbfa' : '#ffffff'
          draw.fillRect(48, y, 864, 38)
          draw.fillStyle = palettes.line
          draw.fillRect(48, y + 37, 864, 1)
          row.forEach((value, column) => text(value, 64 + column * width, y + 24, '15px sans-serif'))
        })
        draw.fillStyle = palettes.line
        draw.fillRect(48, 485, 864, 4)
        draw.fillStyle = palettes.accent
        draw.fillRect(48, 485, 864 * Math.min(1, seconds / 9), 4)
        text('Synthetic data · spreadsheet workflow walkthrough', 48, 518, '13px sans-serif', palettes.muted)
      }

      frame(0, 0)
      const types = ['video/mp4;codecs=avc1.42001f', 'video/mp4', 'video/webm;codecs=vp9']
      const mimeType = types.find(type => MediaRecorder.isTypeSupported(type))
      if (!mimeType) throw new Error('No supported browser media encoder.')
      const stream = canvas.captureStream(15)
      try {
        const recorder = new MediaRecorder(stream, { mimeType, videoBitsPerSecond: 450_000 })
        const chunks = []
        recorder.ondataavailable = event => chunks.push(event.data)
        const stop = new Promise((resolve, reject) => {
          recorder.onstop = resolve
          recorder.onerror = reject
        })
        recorder.start()
        await new Promise(resolve => {
          const began = performance.now()
          const timer = setInterval(() => {
            const seconds = (performance.now() - began) / 1000
            frame(Math.min(3, Math.floor(seconds / 2.25)), seconds)
            if (seconds >= 9) {
              clearInterval(timer)
              resolve()
            }
          }, 67)
        })
        recorder.stop()
        await stop
        const blob = new Blob(chunks, { type: mimeType })
        const url = await new Promise(resolve => {
          const reader = new FileReader()
          reader.onload = () => resolve(reader.result)
          reader.readAsDataURL(blob)
        })
        return { base64: url.split(',')[1], extension: mimeType.includes('mp4') ? 'mp4' : 'webm' }
      } finally {
        stream.getTracks().forEach(track => track.stop())
      }
    })
    const output = path.resolve(__dirname, '../../docs/media', `sales-recording.${recording.extension}`)
    await fs.writeFile(output, Buffer.from(recording.base64, 'base64'))
    process.stdout.write(`Wrote ${output}\n`)
  } finally {
    await browser.close()
  }
}

record().catch(error => {
  console.error(error)
  process.exitCode = 1
})
