# ezkontrol-can-driver

EZkontrol BLDC 모터 컨트롤러를 **Arduino(VCU) + PC 대시보드**로 제어·모니터링하는
벤치 테스트 도구. SKKU HEVEN 전기팀 2026 EV 프로젝트의 구동/CAN 통신 검증용으로 제작.

PC에서 토크/속도를 명령하면 Arduino가 CAN 버스로 EZkontrol 컨트롤러에 전달하고,
컨트롤러가 보내는 텔레메트리(전압·전류·속도·온도·에러)를 실시간 그래프로 본다.

## 구조

```
[PC 대시보드]  ──USB 시리얼──►  [Arduino Uno + CAN Shield]  ──CAN 250kbps──►  [EZkontrol 컨트롤러]
 PyQtGraph         (115200)         MCP2515, VCU 역할          확장 ID 2.0B          BLDC 모터
   │  SET 명령 / 하트비트                  │  50ms 제어 프레임
   ◄── 텔레메트리(T1/T2) ──────────────────┘
```

- **Arduino(VCU)**: 핸드셰이크(0x55→0xAA) 후 50ms마다 제어 프레임(라이프시그널) 송신.
  PC 명령이 500ms 끊기면 데드맨이 작동해 모터를 HALT.
- **PC 대시보드**: 포트 연결 → 모드/목표값 → RUN/STOP. 0.1s 하트비트로 데드맨 유지,
  텔레메트리를 실시간 플롯 + 에러 인디케이터로 표시.

## 디렉터리

| 경로 | 내용 |
|------|------|
| `CAN_DRIVER.ino` | Arduino VCU 펌웨어 (CAN 송수신, 핸드셰이크, 데드맨) |
| `pc/` | PyQtGraph 대시보드 (`canmotor` 패키지) + 테스트 — [실행법은 pc/README.md](pc/README.md) |
| `tools/can_sniffer/` | CAN 버스 로우 프레임 스니퍼 스케치 (디버그용) |
| `docs/` | 설계 스펙 / 구현 계획 문서 |

## EZkontrol 컨트롤러 설정 (최초 1회 필수)

이 드라이버로 제어하려면 컨트롤러가 **CAN 통신 제어 모드**여야 한다. 출고/현재 테스트
컨트롤러는 스로틀 제어 모드라, EZkontrol 스마트폰 앱에서 한 번 바꿔 줘야 CAN 명령이 먹는다.

1. EZkontrol 앱으로 컨트롤러에 Bluetooth 연결 (로그인 비밀번호 = 컨트롤러 시리얼 넘버, 팀 내부 공유)
2. **Setting → Communication** 이동
3. **CAN communication protocol** 값 변경:
   - `1` = 스로틀 제어 (스로틀 입력으로 구동)
   - `2` = CAN 통신 제어 ← **이 값으로 설정**
4. 우측 상단 **Update** 눌러 적용

> 같은 화면의 `Part number` = `239`(0xEF)는 컨트롤러의 CAN 노드 주소(SA).
> 듀얼 구성 시 두 번째 컨트롤러(R)는 `240`(0xF0)으로 따로 설정해야 한다.

## 빠른 시작

```bash
# 1) Arduino IDE에서 "CAN_BUS_Shield"(Seeed) 설치 후 CAN_DRIVER.ino 업로드
# 2) 대시보드 실행
cd pc
uv sync
uv run python -m canmotor
```

자세한 배선·안전 체크리스트·시리얼 프로토콜은 **[pc/README.md](pc/README.md)** 참조.

## ⚠️ 안전

실제 모터를 처음 구동하기 전 반드시 [pc/README.md의 안전 체크리스트](pc/README.md#안전-통합-체크리스트-모터-첫-구동-전)를
따를 것. 무부하(바퀴 들기) + 목표 1A부터 시작한다.
