const scene = document.querySelector('.track-scene');
const track = scene.querySelector('.track');
const runner = scene.querySelector('.demo-runner');
const sprite = runner.querySelector('img');
const bubble = document.querySelector('#demo-bubble');
const playback = document.querySelector('.demo-play');
const playLabel = playback.querySelector('.play-label');
const clock = document.querySelector('.demo-clock');
const frames = {
  swim: ['assets/swim-a.png', 'assets/swim-b.png'],
  cycle: ['assets/cycle-a.png', 'assets/cycle-b.png'],
  run: ['assets/stride-a.png', 'assets/stride-b.png'],
  chute: ['assets/chute-a.png', 'assets/chute-b.png'],
  warmup: ['assets/warmup.png', 'assets/warmup-b.png'],
  dive: ['assets/dive.png', 'assets/dive-b.png'],
  helmet: ['assets/helmet.png', 'assets/helmet-b.png'],
  shoes: ['assets/shoes.png', 'assets/shoes-b.png'],
  harness: ['assets/harness.png', 'assets/harness-b.png'],
  landing: ['assets/landing.png', 'assets/landing-b.png'],
  rest: 'assets/rest.png',
  done: 'assets/finish.png',
};

const MOTION_DURATION = 16000 * (8 / 9) / 0.8;
const START = 9 * 60;
const WORKDAY = 9 * 60;
const REST_START = 3 * 60;
const REST_END = 4 * 60;
const ACTIVE_MINUTES = WORKDAY - (REST_END - REST_START);
const REST_POSITION = REST_START / ACTIVE_MINUTES;
const stageNames = {
  warmup: '준비운동', dive: '다이빙', swim: '수영', helmet: '헬멧 쓰는 중',
  cycle: '사이클', shoes: '러닝화 신는 중', run: '달리기', harness: '낙하산 장비 착용',
  chute: '낙하산 하강', landing: '착지', rest: '점심 휴식', done: '퇴근',
};
let elapsed = 0;
let playing = false;
let previousTick;
let animationFrame;
let bubbleMode = 'intro';

Object.values(frames).flat().forEach((src) => { new Image().src = src; });

function screenPosition(progress, width, height) {
  let remaining = progress * (2 * width + 2 * height);
  if (remaining < width) return [remaining, height, 'swim'];
  remaining -= width;
  if (remaining < height) return [width, height - remaining, 'cycle'];
  remaining -= height;
  if (remaining < width) return [width - remaining, 0, 'run'];
  return [0, Math.min(height, remaining - width), 'chute'];
}

function makeTimeline(width, height) {
  const half = width + height || 1;
  const first = width / (2 * half);
  const turns = [
    ['swim', 0, first, 'helmet'], ['cycle', first, 0.5, 'shoes'],
    ['run', 0.5, 0.5 + first, 'harness'], ['chute', 0.5 + first, 1, null],
  ];
  const stages = [];
  let end = 0;
  let afterLunch = false;
  function add(kind, from, to, duration) {
    if (duration <= 0) return;
    stages.push({kind, from, to, start: end, duration, afterLunch});
    end += duration;
  }
  add('warmup', 0, 0, 1250);
  add('dive', 0, 0, 700);
  for (const [kind, from, to, corner] of turns) {
    const split = !afterLunch && REST_POSITION >= from && REST_POSITION <= to ? REST_POSITION : to;
    add(kind, from, split, (split - from) * MOTION_DURATION);
    if (split === REST_POSITION && !afterLunch) {
      add('rest', split, split, 1800);
      afterLunch = true;
      add(kind, split, to, (to - split) * MOTION_DURATION);
    }
    if (corner) add(corner, to, to, 1700);
  }
  add('landing', 1, 1, 1000);
  return {stages, end};
}

let timeline = makeTimeline(track.clientWidth, track.clientHeight);

function render() {
  const stage = timeline.stages.find(item => elapsed < item.start + item.duration);
  const share = stage ? (elapsed - stage.start) / stage.duration : 1;
  const progress = stage ? stage.from + (stage.to - stage.from) * share : 1;
  const kind = stage ? stage.kind : 'done';
  let dayMinutes = progress * ACTIVE_MINUTES;
  if (kind === 'warmup') dayMinutes = -30 * (1 - share);
  else if (kind === 'rest') dayMinutes += share * (REST_END - REST_START);
  else if (!stage || stage.afterLunch) dayMinutes += REST_END - REST_START;
  const [routeX, routeY] = screenPosition(progress, track.clientWidth, track.clientHeight);
  const x = track.offsetLeft + 1 + routeX;
  const y = track.offsetTop + 1 + routeY;
  const art = frames[kind];
  const moving = stage && stage.from !== stage.to;
  const frameIndex = moving ? Math.floor(elapsed / (kind === 'chute' ? 650 : 135)) % 2 : Number(share >= 0.45);
  const frame = Array.isArray(art) ? art[frameIndex] : art;
  runner.style.left = `${x}px`;
  runner.style.top = `${y}px`;
  runner.style.bottom = 'auto';
  runner.style.transform = 'translate(-50%, -50%)';
  runner.dataset.facing = kind === 'run' ? 'left' : 'right';
  if (sprite.getAttribute('src') !== frame) sprite.src = frame;

  const minutes = Math.floor(START + dayMinutes);
  const hour = String(Math.floor(minutes / 60)).padStart(2, '0');
  const minute = String(minutes % 60).padStart(2, '0');
  const clockText = `${hour}:${minute} ${stageNames[kind]}`;
  if (clock.textContent !== clockText) clock.textContent = clockText;

  bubble.hidden = bubbleMode === 'hidden';
  if (!bubble.hidden) {
    const remaining = Math.ceil(WORKDAY - dayMinutes);
    const text = bubbleMode === 'intro' ? '퇴근까지 한 바퀴!' : kind === 'done' ? '퇴근 시간입니다!' :
      kind === 'warmup' ? '준비운동 중!' : kind === 'rest' ? '점심 시간이에요.' :
      `퇴근까지 ${Math.floor(remaining / 60)}시간 ${remaining % 60}분 남았습니다`;
    if (bubble.textContent !== text) bubble.textContent = text;
    const left = Math.min(Math.max(x + 17, 8), scene.clientWidth - bubble.offsetWidth - 8);
    const top = y >= bubble.offsetHeight + 21 ? y - bubble.offsetHeight - 12 : y + 13;
    bubble.style.left = `${left}px`;
    bubble.style.top = `${top}px`;
    bubble.style.bottom = 'auto';
  }
}

function updatePlayback() {
  playback.setAttribute('aria-pressed', String(playing));
  playLabel.textContent = playing ? '일시 정지' : elapsed >= timeline.end ? '다시 재생' :
    elapsed > 0 ? '이어 재생' : '한 바퀴 재생';
}

function advance(timestamp) {
  if (previousTick !== undefined) {
    elapsed = Math.min(timeline.end, elapsed + timestamp - previousTick);
  }
  previousTick = timestamp;
  if (elapsed >= timeline.end) {
    playing = false;
    bubbleMode = 'remaining';
    updatePlayback();
  }
  render();
  if (playing) animationFrame = requestAnimationFrame(advance);
}

playback.addEventListener('click', () => {
  playing = !playing;
  if (playing) {
    if (elapsed >= timeline.end) elapsed = 0;
    previousTick = undefined;
    bubbleMode = 'hidden';
    animationFrame = requestAnimationFrame(advance);
  } else {
    cancelAnimationFrame(animationFrame);
  }
  updatePlayback();
  render();
});

runner.addEventListener('click', () => {
  bubbleMode = bubbleMode === 'remaining' ? 'hidden' : 'remaining';
  render();
});

new ResizeObserver(() => {
  timeline = makeTimeline(track.clientWidth, track.clientHeight);
  render();
}).observe(scene);
render();

const command = document.querySelector('#install-command');
const copyButton = document.querySelector('.copy-command');
const copyDownload = document.querySelector('.copy-download');
const download = document.querySelector('#windows-download');
const copyStatus = document.querySelector('.copy-status');

async function copyToClipboard(text, confirmation, fallback) {
  try {
    await navigator.clipboard.writeText(text);
    copyStatus.textContent = confirmation;
  } catch {
    fallback();
  }
}

copyButton.addEventListener('click', () => {
  copyToClipboard(command.textContent, '설치 명령을 복사했습니다.', () => {
    const selection = window.getSelection();
    const range = document.createRange();
    range.selectNodeContents(command);
    selection.removeAllRanges();
    selection.addRange(range);
    copyStatus.textContent = '선택한 설치 명령을 복사해 주세요.';
  });
});

copyDownload.addEventListener('click', () => {
  copyToClipboard(download.href, '다운로드 링크를 복사했습니다.', () => {
    copyStatus.textContent = '실행 파일 받기 버튼을 우클릭하거나 길게 눌러 링크 주소를 복사해 주세요.';
  });
});
