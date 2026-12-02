# multi-reference 示例（三参考重建模式）

`reference-map.example.json`：官方三参考模式——
- `<Picture 1>` = WHO+WHERE+视觉世界权威（world_master）；
- `<Picture 2>` = 角色设计（identity_costume，不继承拼版/站姿/灰底）；
- `<Picture 3>` = 姿态结构澄清（pose_structure）；
- `<Video 1>` = 动作/镜头/剪辑参考（不保留其背景/灯光/无关人物）；
- `<Audio 1>` = 时值/音乐/歌词/事件对齐权威。

角色由用户指定优先；每张图的职责写进提示词正文（subject_definitions +
detailed_description），不虚构四个独立素材标签。
