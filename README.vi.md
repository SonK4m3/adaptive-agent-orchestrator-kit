# Adaptive Agent Orchestrator cho Codex

## v2.3.0 — Giảm dữ liệu đưa vào model

Skill hướng dẫn Codex đọc mã theo symbol hoặc khoảng dòng, bỏ qua phần không đổi trong cùng task và lọc log trên máy. Xem [cách dùng](skills/adaptive-agent-orchestrator/references/economy.md#focused-reads). MCP đặt hướng dẫn chung ở đầu task DeepSeek mới. Tỷ lệ cache và số token tiết kiệm phụ thuộc vào nhà cung cấp và từng task.

Để nâng cấp từ v2.2.1 trên máy đã cài đầy đủ, giải nén ZIP mới, chạy `python scripts/manage.py doctor` và kiểm tra các thay đổi cục bộ trước. Nếu biên nhận còn khớp và bạn muốn thay các thành phần của kit có sao lưu, chạy `python scripts/manage.py install --replace`, rồi mở lại Codex. Giữ nguyên cấu hình MCP và AGENTS.md đã có.

## Cài global trên máy mới

Giải nén ZIP, mở terminal tại thư mục chứa scripts và chạy với Python 3.11 trở lên. Dùng Python 3.14 để đọc usage DSH v4 nén Zstandard.

```sh
python scripts/global_setup.py
```

Lệnh cài hai skill, chín role, công cụ đo và thêm hai khối vào AGENTS.md và config.toml trong CODEX_HOME (mặc định ~/.codex). Xem trước bằng --preview. Có thể dùng --target PATH cho Codex home khác. [Quy tắc global](guides/GLOBAL-AGENTS.md) tự điều phối và báo usage ngay cả khi chỉ Codex làm việc. Không cần gửi handover. Codex có thể gửi đầu vào được phép tới DeepSeek và phát sinh phí. Dữ liệu trước phản hồi cuối chỉ là ước tính.

Cài Git và DeepSeek Harness trên máy đích. Cấu hình DEEPSEEK_API_KEY trong môi trường khởi chạy Codex hoặc bật đăng nhập đã lưu theo [hướng dẫn headless](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/bundle/headless/README.md#credentials). Không đặt khóa trong repo. Mở lại Codex, kiểm tra bằng `codex mcp get deepseek_async`. Nếu thiếu DSH hoặc xác thực, Codex xử lý tại chỗ khi khả thi.

Nếu đã có cấu hình xung đột, kiểm tra thủ công trước khi cài lại. Gỡ hai khối bằng `python scripts/global_setup.py --detach` trước khi chạy `python scripts/manage.py uninstall`. Không sửa khối đã đánh dấu. Lệnh manage.py riêng vẫn chỉ cài các thành phần của kit.

Bộ skill Codex cài được cho công việc phần mềm: chọn topology L0–L3 nhỏ nhất nhưng hữu ích, ưu tiên DeepSeek Harness cho coding task đủ rõ và delegation có lợi, thích ứng theo bằng chứng mới, còn Root giữ trách nhiệm tích hợp và nghiệm thu.

**Ưu tiên:** làm đúng, đủ yêu cầu → deadline/thời gian → token và chi phí.

## Dùng Codex và DeepSeek với chi phí thấp

Ví dụ trong Codex, sau khi cài skill và cấu hình [DeepSeek Harness](guides/DEEPSEEK-CODEX-ONBOARDING.md#2-configure-the-deepseek-credential)

> $adaptive-agent-orchestrator Tối ưu chi phí, thời gian linh hoạt. Sửa lỗi nhập CSV có dấu phẩy trong ô, giữ tương thích và bổ sung kiểm thử hồi quy.

Codex tự xử lý việc nhỏ. Với phần việc tách được, Codex ưu tiên giao một gói rõ ràng cho DeepSeek nếu tổng công giao việc, tích hợp, kiểm thử và sửa lại vẫn có lợi. Với việc phức tạp, Codex chốt thiết kế và kiểm tra từng chặng trước khi giao phần phụ thuộc. Thiếu quyền hoặc khóa API thì Codex tiếp tục phần có thể làm tại chỗ.

[Công cụ lập kế hoạch cục bộ](skills/adaptive-agent-orchestrator/references/economy.md) giúp chọn phần việc khi số lượt gọi có hạn. Công cụ không gọi API. Số lượt gọi khác với hạn mức tiền. Chỉ so sánh chi phí khi có dữ liệu cùng đơn vị và kết quả đạt cùng yêu cầu.

## Giảm ngữ cảnh cho Codex

Dùng `cost.py RUN_ID --brief` để chốt nhanh. Với nhiều lượt cùng thư mục, liên kết job đúng từng lượt trước rồi dùng `cost.py RUN_ID --also RUN_ID_2 --brief`. Công cụ từ chối lượt hoặc worker trùng. Chỉ so sánh với một lượt đối chứng riêng bằng `--compare BASE_RUN_ID`. Số liệu tạm tính không cộng dồn qua các lần chụp.

Với JSONL mỗi dòng là một mẫu số, dùng [metrics.py](skills/adaptive-agent-orchestrator/scripts/metrics.py) theo mẫu `python metrics.py samples.jsonl frame_ms --group scene`. Mỗi nhóm có số mẫu, trung vị và P95 theo thứ hạng gần nhất. Giữ cùng đơn vị và điều kiện đo. Dữ liệu hỏng làm lệnh thất bại.

## Đo chi phí theo lượt

Trong thư mục chạy task, dùng Python với [cost.py](skills/adaptive-agent-orchestrator/scripts/cost.py) và đối số RUN_ID. Thêm --compare BASE_RUN_ID sau khi hai lượt ở cùng thư mục đã kết thúc. Công cụ hiển thị bước có output lớn nhất trong mỗi job và so sánh token riêng từng bên. Dữ liệu thiếu hoặc dở dang không dùng để suy ra mức tiết kiệm. Giá tham khảo trong script có ngày tra cứu. Đối chiếu lại nếu biểu giá thay đổi.

Ngân sách output 4k hoặc 8k là mục tiêu mềm tùy phạm vi. Khi cần thêm dung lượng, chia thành phần có thể kiểm chứng hoặc báo rõ phần chưa xong. Codex vẫn kiểm tra tích hợp và nghiệm thu đầy đủ.

## Khi DeepSeek hết thời gian

Worker ưu tiên lưu bản vá sớm và chạy kiểm thử đúng phạm vi. Codex kiểm tra phần đã làm và chịu trách nhiệm nghiệm thu tích hợp. Khi wrapper hết giờ và dọn tiến trình thành công, công cụ thống kê có thể khôi phục các bước đã ghi nhận từ nhật ký DSH v4. Dòng `partial` chỉ tính các bước đo được. Nếu nhật ký thiếu, hỏng hoặc không xác định được đúng lượt, chi phí vẫn chưa rõ. Trạng thái timeout giữ nguyên. Không tự gửi lại job để lấy số liệu.

## Chạy DeepSeek khi đóng Codex trên Windows

[Bật dịch vụ theo tài khoản Windows](guides/INSTALLATION.md#optional-windows-independent-worker-service) cho MCP stdio. Sau khi nhận mã task và `execution_host=windows-task-scheduler`, bạn có thể đóng Codex. DSH vẫn có thể dùng credit đến khi xong chặng đã nhận hoặc hết hạn. Mở lại đúng project để xem kết quả, duyệt patch và quyết định chặng tiếp theo. Dịch vụ không tự khởi động lại task khi đăng xuất hoặc reboot.

## Xem tiến độ trong chat

Thử `$adaptive-agent-orchestrator Hiển thị các nhánh công việc và bằng chứng nghiệm thu ngay trong chat.`
[Chế độ hiển thị](skills/adaptive-agent-orchestrator/references/inline-visualization.md) dùng Visualize nếu có. Khi thiếu công cụ hoặc bạn yêu cầu “chỉ văn bản”, Codex tóm tắt bằng chữ. Task nhỏ mặc định chỉ dùng Root, không cần giao diện. Dữ liệu phản ánh thời điểm trả lời, không tự cập nhật liên tục.

## Thành phần

- Hai kit skill với mục đích riêng: `adaptive-agent-orchestrator` chỉ dùng cho task và `adaptive-orchestrator-setup` chỉ dùng cho cài đặt/cập nhật.
- 11 sơ đồ Mermaid cho routing, root-only, focused, collaborative, full orchestration, debug, deadline, tiết kiệm, đổi scope, Jev-assisted và review song song.
- 9 role có namespace trong `profiles/adaptive/codex/agents/`, gồm `ao_deepseek_worker` để chuyển task giới hạn sang DSH; skill vẫn dùng được nếu không cài role.
- Policy DeepSeek-first có điều kiện: task nhỏ hoặc delegation không phù hợp có thể ở Root; Codex fallback chọn theo năng lực và model pin thực tế; handoff có kiểm tra writer và nghiệm thu độc lập.
- Hai profile tài nguyên: `adaptive` (capacity 4) và `adaptive-max-2-subagents` (capacity 2); dùng chung skill và model bindings hiện tại. Profile không ép topology.
- Template task/delegation/run record, hướng dẫn model/evidence, protocol đánh giá và coding fixture.
- [Graph snapshot](skills/adaptive-agent-orchestrator/assets/graph-record.md) theo workstream, kiểm tra ownership/handoff và harness khảo sát riêng biệt; [gate runtime và coverage](docs/validation/AGENT-GRAPH-IMPLEMENTATION-2026-10-01.md) được ghi rõ, chưa coi là multi-agent pass.
- Installer Python chuẩn, manifest toàn vẹn, lệnh doctor, backup có thể khôi phục và checksum ZIP.

Diagram chỉ mô tả pattern, không phải workflow engine thực thi được. Hành vi Codex đến từ `SKILL.md` và khả năng subagent của runtime. Jev chỉ là hướng tích hợp tùy chọn được mô tả; gói này không cài hay chạy Jev.

## Cài đặt

**Claude Code:** cùng bộ kit này cài vào `~/.claude` bằng `python scripts/setup.py --runtime claude`. Xem [hướng dẫn Claude Code](guides/CLAUDE-CODE.md) (bằng tiếng Anh). Các bước bên dưới mặc định dành cho Codex.

### Setup project-local bằng AI

Dùng `adaptive-orchestrator-setup` chỉ cho cài đặt/cập nhật kit, không dùng cho task lập trình.

Khi skill đã được publish lên repository:

```sh
npx skills add https://github.com/SonK4m3/adaptive-agent-orchestrator-kit --skill adaptive-orchestrator-setup
```

Hoặc gửi Codex toàn bộ [skill setup](skills/adaptive-orchestrator-setup/SKILL.md), kèm đường dẫn project đích. Skill bắt đầu bằng preview chỉ đọc và chờ duyệt trước khi ghi: cài skill runtime `adaptive-agent-orchestrator` vào `.agents/skills/`, role tùy chọn vào `.codex/agents/`, thêm routing runtime ở cuối `AGENTS.md` và giữ nội dung cũ; không cài đệ quy skill setup. Cap profile chỉ được merge vào `.codex/config.toml` khi đã duyệt; không sửa global config, root model/effort, approvals hay credentials. Khuyến nghị pilot `adaptive-max-2-subagents`, không ép số agent. JEV mặc định không bật và không phải điều kiện để dùng L0–L3. Lệnh cài remote chưa được chạy kiểm chứng trong thay đổi này.

Để dùng chung cho mọi project, gửi `$adaptive-orchestrator-setup Cài ở phạm vi người dùng và đăng ký DeepSeek Async MCP global. Cho tôi xem trước thay đổi.` Xem [hướng dẫn](guides/INSTALLATION.md#global-async-mcp).

Sau setup, mở chat Codex mới tại project và dùng `$adaptive-agent-orchestrator` cho task. Chỉ dùng `$adaptive-orchestrator-setup` khi cài đặt/cập nhật kit. Kiểm tra file không thay thế bằng chứng runtime discovery/dispatch.

Nếu teammate chưa cài DeepSeek Harness, xem [hướng dẫn onboarding DSH + Codex](guides/DEEPSEEK-CODEX-ONBOARDING.md): cài Desktop/CLI, cấu hình API key, test `dsh`, rồi cài role/helper vào project.

### Installer Codex-home hiện có

Setup tự check stable release khi bắt đầu, báo link release notes và hỏi riêng trước khi tải/chạy (mặc định No). Check lỗi thì cảnh báo và tiếp tục bản local; bỏ qua bằng `.\setup.ps1 -Offline` hoặc `sh ./setup.sh --offline`. Check/update chủ động: `.\update.ps1 -CheckOnly`, `.\update.ps1`, hoặc `sh ./update.sh --check`, `sh ./update.sh`. Lệnh chủ động lỗi trả exit code khác 0. Đây là so sánh VERSION của bộ source, không phải phiên bản đã cài ở từng project.

Skill setup dùng `python scripts/update.py --check --json`, rồi `--stage-dir PATH_MOI` nếu user duyệt tải: không chạy installer Codex-home, mà preview lại setup project-local. Xem [cơ chế update và giới hạn](guides/UPDATES.md). Chưa có background service hay thay đổi global config.

Cần Python 3.11 trở lên, không cần package bên thứ ba. Giải nén ZIP và chạy setup tương tác:

```sh
# macOS/Linux
./setup.sh
```

```powershell
# Windows PowerShell
.\setup.ps1
```

Setup hỏi profile, 9 role tùy chọn, có cài preset runtime vào file riêng hay không (mặc định không), Codex home đích và thư mục project cần đăng ký skill. Setup cài cả hai kit skill theo mặc định; dùng `manage.py install --skill adaptive-agent-orchestrator` nếu chỉ muốn skill runtime. Sau khi cài thành công, setup tự thêm block chỉ dẫn runtime vào cuối `AGENTS.md` của project đã chọn; giữ nguyên nội dung cũ, không thêm trùng khi chạy lại. Enter tại bước chọn project để bỏ qua. Mặc định Codex home dùng `$CODEX_HOME` hoặc `~/.codex`. Muốn cài không tương tác thì dùng installer trực tiếp:

```sh
python3 scripts/manage.py install
python3 scripts/manage.py doctor
python3 scripts/register_project.py --project /path/to/project
```

Mặc định cài vào `$CODEX_HOME` hoặc `~/.codex`. Dùng `--target PATH` để chọn Codex home khác. `manage.py install` mặc định cài cả hai kit skill (`adaptive-agent-orchestrator` và `adaptive-orchestrator-setup`); dùng `--skill adaptive-agent-orchestrator` nếu chỉ muốn skill runtime. `register_project.py` chỉ thêm routing cho skill runtime `adaptive-agent-orchestrator`, không route skill setup. Chỉ cài skill không cài role bằng `--parts skills`; chỉ cài role bằng `--parts roles`.

Nếu chọn roles, installer cũng cài wrapper đồng bộ, MCP bridge bất đồng bộ, job store và process guard. Role `ao_deepseek_worker` ưu tiên các tool MCP khi server được cấu hình; nếu chưa có thì vẫn gọi `dsh --profile headless` đồng bộ. MCP trả task ID, trạng thái bền vững và patch trong workspace riêng; không tự áp patch vào repo gốc. Workspace riêng không phải OS sandbox, quyền DSH thực tế chưa được xác minh. Prompt và file đầu vào đã chọn sẽ được gửi tới dịch vụ DeepSeek; không giao secrets. Xem [hướng dẫn cài MCP tùy chọn](guides/INSTALLATION.md#optional-asynchronous-deepseek-mcp-bridge).

Hướng dẫn DSH được lưu tại [DeepSeek Harness + Codex onboarding](guides/DEEPSEEK-CODEX-ONBOARDING.md), gồm cài `dsh` trong PATH, cấu hình credential riêng, smoke test one-shot có thể tính quota, cài kit vào project, kiểm tra lần giao việc đầu tiên và xử lý lỗi thường gặp.

Installer không sửa `config.toml`. Nếu đích đã có nội dung khác, installer dừng an toàn; chỉ thay khi truyền `--replace`, và bản cũ được giữ backup trong `.adaptive-agent-orchestrator-backups/`. Mở phiên Codex mới sau khi cài để runtime nhận skill/role. Alias `astra-orchestrator` đã cài trước đó được giữ nguyên, không tự xoá và không còn dùng cho task mới; cần tự rà soát block routing cũ trong `AGENTS.md` của project.

Muốn bật preset capacity 2 trong phiên CLI mới:

```sh
python3 scripts/manage.py install --profile adaptive-max-2-subagents --with-profile-config
codex -p adaptive-max-2-subagents
```

Preset cài vào `<CODEX_HOME>/adaptive-max-2-subagents.config.toml`, giữ nguyên root model và approvals. Profile chỉ giới hạn tài nguyên; task quyết định chọn L0/L1/L2/L3. Runtime/account vẫn cần xác nhận hỗ trợ cấu hình và model.

Repo tổ chức theo `profiles/`, `guides/`, `scripts/`, `tests/` như upstream; `skills/` giữ hai kit skill dùng chung giữa các profile (`adaptive-agent-orchestrator` cho task và `adaptive-orchestrator-setup` cho cài đặt/cập nhật), `eval/` chứa scenarios/rubrics/fixtures/oracles và `docs/validation/` lưu báo cáo đã review. Xem [đối chiếu upstream](guides/UPSTREAM-COMPARISON.md), [profile](guides/PROFILES.md) và [migration](guides/MIGRATION.md).

```sh
python3 scripts/manage.py uninstall  # backup rồi chỉ gỡ thành phần có receipt
python3 scripts/manage.py restore BACKUP_ID # khôi phục backup, đồng thời giữ bản hiện tại
python3 scripts/manage.py doctor     # kiểm tra integrity gói và hash phần đã cài
```

Nếu nội dung đã cài bị sửa, uninstall sẽ từ chối trừ khi dùng `--force`; kể cả vậy vẫn tạo backup trước. Có thể khôi phục bằng backup ID mà lệnh in ra. File không liên quan và cấu hình Codex được giữ nguyên. `doctor` chỉ kiểm tra file offline, không chứng minh runtime đã nạp skill/model.

## Sử dụng và kiểm thử

Skill độc lập `task-retro-survey` nằm trong `.agents/skills/task-retro-survey/` của source checkout để team khảo sát trước/trong/sau task và làm retro. Copy cả folder cho đồng nghiệp; log lưu trong `runs/` được ignore, findings chỉ là đề xuất. Xem [hướng dẫn sử dụng/chia sẻ](guides/TASK-RETRO-SURVEY.md). Skill này được phân phối riêng, không cài qua installer orchestrator.

Đánh giá topology/contract theo [scenario và rubric](eval/scenarios/orchestration.md). Chạy `python scripts/run_orchestration.py --model MODEL --effort EFFORT` để thu trace bốn scenario, tối đa 600 giây mỗi run. Runner thực thi shell không sandbox/không hỏi approval trong scratch workspace; chỉ chạy khi đã cho phép phạm vi này. Log nằm trong `dist/` được ignore. Check hành vi/scope được tự động hóa; dispatch, contract, adaptation và tính chính xác của báo cáo cần đọc trace. Một run mỗi scenario chưa đủ kết luận độ ổn định.

Gọi `$adaptive-agent-orchestrator` trong task lập trình; chỉ gọi `$adaptive-orchestrator-setup` khi cài đặt/cập nhật kit. Cung cấp spec và deadline/ngân sách thực tế nếu có. Skill đánh giá complexity riêng với independence, chọn topology, lưu bằng chứng nghiệm thu và chỉ mở rộng khi phát hiện mới có lý do.

```sh
python3 scripts/validate_package.py
python3 -m unittest discover -s tests -v
```

Muốn thử fixture: copy `eval/fixtures/independent` ra scratch project, yêu cầu Codex implement `TASK.md` bằng skill, sau đó đặt `ORCHESTRATOR_FIXTURE` tới bản copy và chạy `node --test eval/oracles/independent.test.mjs`.

Xem [hướng dẫn tiếng Anh](README.md), [kết quả và giới hạn xác minh](VALIDATION.md), [scenario](eval/scenarios/catalog.md), [ghi nhận nguồn](ATTRIBUTION.md) và [hướng dẫn phát hành](guides/RELEASING.md).

Gói chưa có benchmark so sánh đủ điều kiện chất lượng; không khẳng định tiết kiệm token/thời gian hay tốt nhất cho mọi task. GitHub Actions được cấu hình để test Windows/macOS/Linux, nhưng trạng thái xanh chỉ được khẳng định sau khi workflow chạy thật.

[Thống kê token từng agent](guides/AGENT-USAGE.md)
