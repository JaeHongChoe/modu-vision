"""Published timm checkpoints accepted for the isolated dense feature engine."""

BACKBONES = {
    "patch_resnet18": (
        "resnet18.a1_in1k",
        "resnet18.a1.safetensors",
        "80c49dee3da4822c009c5a7fe591e9223c5a2cfcf95a4067ca4dfb5a7b89c612",
    ),
    "patch_resnet34": (
        "resnet34.a1_in1k",
        "resnet34.a1.safetensors",
        "829a220f9529d2b1ffdc8719d3273463001e0daf411eaf1916865d9db62c0ed2",
    ),
    "patch_dinov2_s": (
        "vit_small_patch14_reg4_dinov2.lvd142m",
        "vit_small_patch14_reg4_dinov2.lvd142m.safetensors",
        "dca70548ecd7b03ffba6172c4db403014511b5ee6073f9fca72ba9e6e602a25d",
    ),
    "patch_dinov2_b": (
        "vit_base_patch14_reg4_dinov2.lvd142m",
        "vit_base_patch14_reg4_dinov2.lvd142m.safetensors",
        "c24ecfb4a1d8ca79193f6b9efcffc461872a09ddac43a0931357e4802931a006",
    ),
}

WIDE_RESNET = (
    "wide_resnet50_2.racm_in1k", "wide_resnet50_2.racm_in1k.safetensors",
    "03b71d65fb2c73bb0de079a1781009f27a782ec481d2f64ab3bde9b1cdec3000",
)
