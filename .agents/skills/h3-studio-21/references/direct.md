# 从创意到可拍的分镜

使用前先看 `studio schema` 或读取附带的[双人样例](../assets/ferry.json)。下文中的 PROJECT 是用户工作区内独立影片文件夹。先选择一个未占用的路径。已存在工程请用 revise。

## 导演操作

1. 写一句故事目标。每场给出时空、参与者、动作起因和结果、离场时的状态。每个镜头只承担一个可观察事件。用反应、视线和声音连接镜头。长戏按场分章，每章记录 summary，结尾保留必要的道具、朝向和伤势。
2. 用稳定英文 ID 绑定素材。设计图可以用 design，引用关联图用 references。自有图片和授权音频用 file，例如 assets/lin.png，同时记录 rights。立项完成后将文件放到指定位置。禁止填写网络 URL。相同角色换造型可新建带 references 的素材并交代 bridge。
3. 先写可审阅的中文 beat，再写单次连贯动作的 visual 和环境 sound，建议视觉描述使用清晰英文。文本字段中不手写模型标签。每个角色有明确位置、朝向和动作。不要用“保持一致”代替物理描述。参考图中的物体和画面主体数量要匹配。
4. 自行写出完整 JSON。CLI 的 `new PROJECT --idea "..." --seconds 60` 只提供计时骨架，需要你进行真实创作，不能当作模型生成。纯文字讨论无需建工程。

## 数据要点

- 24 fps，frames 是剪辑长度。trim 是原片入点帧。speed 取 0.75–1.35。实际用时为所有 frames 减掉各对镜头共用的 overlap，再除以 24。末镜淡黑用 fade_out。cut 不重叠。dissolve 或 black 要设置正数 overlap。跨章接缝采用硬切。
- text 用于无角色参考的单镜。reference 绑定 scene、positions 和 props。continue 明确 from 为剪辑顺序上的直接前镜。keyframes 指定 first 或 last。quality 选 draft 或 standard。真实拍摄优先给对白、动作和关键身份镜头用 standard，先做小样验证。
- positions 指定每位演员的 zone、facing、look、holding 和 action。end 只覆盖状态有变化的角色，给出变化后的完整站位。连续镜交换左右、换造型或越轴时交代 bridge。不要写假说明消除警告。
- speech.mode 选 ambience、mute、native 或 voiceover。native 要出镜的 actor 和 text，不变速。actor 的 voice 指向语音参考素材。voiceover 选 source=recording 和 asset，或 system，或 qwen 和 voice_name。cue_in、cue_out 是该镜剪辑后的相对帧。字幕覆盖用 caption。
- 背景轨 room、music 分开设置。指定授权素材 asset，或用 mood 从同类已登记素材中按 ID 稳定匹配。gain_db 调电平，offset 为原音轨入点帧。不要让单个镜头生成跨全剧配乐。
- 对话场景先让观众看清谁在说话，再用反打。脸被遮住的镜头无法用于验收对口型。动作场景优先拆成动作、接触和反应三镜。检查预演后再决定生成长度。


## 走位预演

先使用 `new PROJECT --minute` 看一份真实可运行的双人工程。编写新剧本时，位置尽量明确为左、左中、中、右中、右或最左和最右，也可用 left、center left、center、center right、right、far left、far right。出场使用 positions，离场状态写在 end。交接道具时给同一个道具分配稳定 ID，同时更新交出和接收两方的 holding。下一镜的初始持物必须匹配。单镜绘图只示意主要道具和横向位移。

预演仅提供站台、水岸和通用室内构图。指定服装、帽子、围巾和场景特征可帮助区分人物。钟表时间可在对应场景或道具描述中写成 HH:MM。复杂造型、真实外貌、口型和镜头焦段需另行验证。

竖屏少用长句。读时间轴的 captions 检查自动分屏起止，标有 proportional 的时间是按文字长度分配。UNKNOWN_CAPTION_SPEED 表示阅读时间可能不足，应压缩文案或给更多时长。
