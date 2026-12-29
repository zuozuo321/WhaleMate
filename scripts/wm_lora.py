"""V5 Turbo 专用。在单一推理子进程中调整已加载的 LoRA，不改磁盘模型。"""

from contextlib import contextmanager


class VoiceAdapter:
    """保留 PEFT 的两个低秩矩阵，切换时以原始 100% 模型为锚点。"""

    def __init__(self, torch):
        self.torch = torch
        self.layers = []
        self.percent = 100
        self.original = []

    def _capture(self, model, _keys):
        # PEFT 训练权重已加载，但 merge_and_unload 还没被调用。
        for layer in model.modules():
            if "default" not in getattr(layer, "lora_A", {}):
                continue
            target = layer.get_base_layer()
            a = layer.lora_A["default"].weight.detach()
            b = layer.lora_B["default"].weight.detach()
            if (a.ndim != 2 or b.ndim != 2 or a.shape[0] != b.shape[1]
                    or target.weight.shape != (b.shape[0], a.shape[1])):
                raise ValueError("不支持该 LoRA 投影结构")
            # 只保存小矩阵，默认不复制整套模型。
            self.layers.append((target, a.float().cpu(), b.float().cpu(),
                                float(layer.scaling["default"])))

    @contextmanager
    def observe(self, tts_module):
        original = tts_module.get_peft_model

        def attach(*args, **kwargs):
            model = original(*args, **kwargs)
            model.register_load_state_dict_post_hook(self._capture)
            return model

        tts_module.get_peft_model = attach
        try:
            yield
        finally:
            tts_module.get_peft_model = original

    def select(self, percent: int):
        if type(percent) is not int or not 0 <= percent <= 120:
            raise ValueError("LoRA 强度需要 0 到 120 的整数")
        if percent == self.percent:
            return
        if not self.layers:
            raise RuntimeError("未识别 V5 LoRA 层，不能切换强度")
        # 每次从相同基准重建，不在上一次结果上继续叠加，避免反复切换造成累计误差。
        with self.torch.no_grad():
            if not self.original:
                self.original = [layer.weight.detach().to("cpu", copy=True)
                                 for layer, *_ in self.layers]
            # 一旦中途出错，旧强度已不可信。下次即使选回旧值也要逐层重建。
            self.percent = None
            for base, (target, a, b, scale) in zip(self.original, self.layers):
                # 使用实际合并后的权重作 100%，恢复时直接复制，以免重复舍入。
                value = base
                if percent != 100:
                    value = base.float() + (b @ a) * (scale * (percent - 100) / 100)
                target.weight.copy_(value)
        self.percent = percent
