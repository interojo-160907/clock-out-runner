const scene = document.querySelector('.track-scene');
const track = scene.querySelector('.track');
const runner = scene.querySelector('.demo-runner');
const sprite = runner.querySelector('img');
const bubble = document.querySelector('#demo-bubble');
const playback = document.querySelector('.demo-play');
const playLabel = playback.querySelector('.play-label');
const speed = document.querySelector('#speed');
const clock = document.querySelector('.demo-clock');
const frames = {
  swim: ['assets/swim-a.png', 'assets/swim-b.png'],
  cycle: ['assets/cycle-a.png', 'assets/cycle-b.png'],
  run: ['assets/stride-a.png', 'assets/stride-b.png'],
  chute: ['assets/chute-a.png', 'assets/chute-b.png'],
  rest: 'assets/rest.png',
  done: 'assets/finish.png',
};

const LAP_DURATION = 16000;
const START = 9 * 60;
const WORKDAY = 9 * 60;
const REST_START = 3 * 60;
const REST_END = 4 * 60;
const ACTIVE_MINUTES = WORKDAY - (REST_END - REST_START);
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

function render() {
  const dayMinutes = (elapsed / LAP_DURATION) * WORKDAY;
  const activeMinutes = Math.min(dayMinutes, REST_START) + Math.max(0, dayMinutes - REST_END);
  const rest = dayMinutes >= REST_START && dayMinutes < REST_END;
  const done = elapsed >= LAP_DURATION;
  const [routeX, routeY, sport] = screenPosition(activeMinutes / ACTIVE_MINUTES, track.clientWidth, track.clientHeight);
  const x = track.offsetLeft + 1 + routeX;
  const y = track.offsetTop + 1 + routeY;
  const cadence = sport === 'chute' ? 650 : 135;
  const frame = done ? frames.done : rest ? frames.rest : frames[sport][Math.floor(elapsed / cadence) % 2];
  runner.style.left = `${x}px`;
  runner.style.top = `${y}px`;
  runner.style.bottom = 'auto';
  runner.style.transform = 'translate(-50%, -50%)';
  runner.dataset.facing = sport === 'run' && !rest && !done ? 'left' : 'right';
  if (sprite.getAttribute('src') !== frame) sprite.src = frame;

  const minutes = Math.floor(START + dayMinutes);
  const hour = String(Math.floor(minutes / 60)).padStart(2, '0');
  const minute = String(minutes % 60).padStart(2, '0');
  const label = done ? '퇴근' : rest ? '점심 휴식' : elapsed === 0 ? '출근' : '근무 중';
  const clockText = `${hour}:${minute} ${label}`;
  if (clock.textContent !== clockText) clock.textContent = clockText;

  bubble.hidden = bubbleMode === 'hidden';
  if (!bubble.hidden) {
    const remaining = Math.ceil(WORKDAY - dayMinutes);
    const text = bubbleMode === 'intro' ? '퇴근까지 한 바퀴!' : done ? '퇴근 시간입니다!' :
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
  playLabel.textContent = playing ? '일시 정지' : elapsed >= LAP_DURATION ? '다시 재생' :
    elapsed > 0 ? '이어 재생' : '한 바퀴 재생';
}

function advance(timestamp) {
  if (previousTick !== undefined) {
    elapsed = Math.min(LAP_DURATION, elapsed + (timestamp - previousTick) * Number(speed.value));
  }
  previousTick = timestamp;
  if (elapsed >= LAP_DURATION) {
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
    if (elapsed >= LAP_DURATION) elapsed = 0;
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

speed.addEventListener('input', () => speed.setAttribute('aria-valuetext', `${speed.value}배`));
new ResizeObserver(render).observe(scene);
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
