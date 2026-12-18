<p align="center">
  <img src="assets/runner.png" alt="" width="64">
</p>

<h1 align="center">퇴근 러너</h1>

<p align="center">화면 가장자리를 한 바퀴 돌면 퇴근.</p>

<p align="center">
  <a href="https://github.com/interojo-160907/clock-out-runner/releases/latest/download/ClockOutRunner.exe"><strong>Windows 내려받기</strong></a>
  &nbsp;·&nbsp;
  <a href="https://interojo-160907.github.io/clock-out-runner/">소개 및 움직임 미리보기</a>
  &nbsp;·&nbsp;
  <a href="https://github.com/interojo-160907/clock-out-runner/releases">변경 내역</a>
</p>

<p align="center">
  <img src="assets/settings.png" alt="퇴근 러너 설정 창. 출퇴근 시간, 달릴 모니터, 캐릭터 크기와 색상, 휴식 시간을 설정할 수 있습니다." width="470">
</p>

## 한 바퀴가 하루

아래쪽에서 오른쪽으로 수영하고, 오른쪽 벽은 자전거로 올라갑니다. 화면 위쪽을 왼쪽으로 달리고, 왼쪽 벽에서 낙하산으로 내려와 착지하면 퇴근입니다.

러너는 출근 30분 전부터 화면 왼쪽 아래에서 준비운동을 합니다. 출발하면 오른쪽, 위쪽, 왼쪽을 거쳐 제자리로 돌아옵니다. 중간에 컴퓨터를 켜도 그 시각에 맞는 곳에서 시작하고, 점심이나 휴식 시간에는 자리에 앉아 쉽니다.

| 하고 싶은 일 | 사용법 |
| --- | --- |
| 지금 상태 보기 | 러너를 클릭하면 퇴근까지 남은 시간과 예정된 다음 휴식까지 남은 시간이 표시됩니다. 휴식 중에는 휴식 이름을 보여줍니다. |
| 시간 입력하기 | 출퇴근·휴식·잔업 시간 칸에 `0830` 또는 `08:30`을 입력합니다. |
| 요일별로 일정 바꾸기 | 기본 **일별 적용**은 매일 같은 일정을 사용합니다. **주별 적용**을 선택하면 월~일 표가 열립니다. 다른 요일의 출퇴근·휴식·휴무만 수정하고 **적용 → 저장**하면 매주 반복됩니다. |
| 잔업 시간 넣기 | **잔업 추가**를 체크하고 종료 시각을 입력하거나 **+30분**, **+1시간**, **+2시간**을 눌러 기본 퇴근 시각에 더합니다. |
| 러너 옮기기 | 잡고 끌면 발버둥을 치고, 놓으면 현재 시간에 맞는 궤도 위치로 달려갑니다. 수영 중에는 물결이 잡은 자리에 남고, 러너가 물가로 돌아오면 짧게 점프해 다시 물에 들어갑니다. |
| 화면과 러너 고르기 | 달릴 모니터, 크기 세 단계, 검정·흰색·하늘색·주황색 중 하나를 고릅니다. |
| 바로 한 바퀴 보기 | 설정창의 **한 바퀴 미리보기**에서 준비운동, 휴식, 복귀, 골인 말풍선을 볼 수 있습니다. |
| 화면 깨짐 효과 켜기 | **퇴근할 때 화면 깨짐 효과**를 체크하면 마지막 골인 때 선택한 모니터의 화면이 조각으로 떨어지고, 검은 화면을 거쳐 실제 바탕화면이 서서히 돌아옵니다. 기본값은 꺼짐입니다. |

화면 깨짐 효과는 선택한 모니터의 한 프레임을 재생 중에만 메모리에 보관합니다. 조각별 화면을 렌더링하는 방식은 [CC0 Godot 유리 파쇄 예제](https://godotshaders.com/shader/simple-glass-broken/)를 참고했고, Windows용 효과는 Qt로 구현했습니다.
| 로그인할 때 자동 실행 | 설정창에서 **Windows에 로그인하면 자동으로 실행**을 체크하고 저장합니다. |

## Windows 설치

[실행 파일](https://github.com/interojo-160907/clock-out-runner/releases/latest/download/ClockOutRunner.exe)을 내려받고 더블클릭하세요. 퇴근 러너가 설치되거나 최신 버전으로 바뀐 뒤 자동으로 실행됩니다. PowerShell에서 아래 명령으로도 설치할 수 있습니다.

```powershell
irm https://interojo-160907.github.io/clock-out-runner/install.ps1 | iex
```

설치 위치는 `%LOCALAPPDATA%\ClockOutRunner`입니다. 설정은 나중에도 작업표시줄의 트레이 아이콘에서 다시 열 수 있습니다.

### 업데이트 확인

작업표시줄의 퇴근 러너 아이콘을 우클릭하고 **업데이트 확인**을 선택하세요. 새 버전이 있으면 **새 실행 파일 받기**로 내려받고 더블클릭하면 됩니다. 출퇴근 시간, 휴식 시간 등 저장해 둔 설정을 이어서 사용합니다.

v1.1.4부터 트레이 메뉴와 [소개 페이지](https://interojo-160907.github.io/clock-out-runner/#install)의 **다운로드 링크 복사**로 최신 Windows 실행 파일 주소를 공유할 수 있습니다.

지원 환경은 Windows 64비트입니다.

## Windows에서 빌드

```powershell
python -m pip install -r requirements.txt
python -m PyInstaller --onefile --windowed --name ClockOutRunner --icon runner.ico edge_runner.py
```

빌드 결과는 `dist/ClockOutRunner.exe`에 생성됩니다.
