# Tier B Extras: Ambient/BGV audio channels, SNS phone chat UI, and CG Gallery

init python:
    renpy.music.register_channel("ambient", mixer="sfx", loop=True)
    renpy.music.register_channel("bgv", mixer="voice", loop=True)

    import os
    def _list_gallery_thumbs():
        gdir = os.path.join(config.gamedir, "images", "gallery")
        if not os.path.isdir(gdir):
            return []
        return sorted(f for f in os.listdir(gdir) if f.endswith(".webp"))

    gallery_thumbs = _list_gallery_thumbs()
    gallery_selected = None

screen sns_bubble_screen(spk, txt):
    modal True
    add Solid("#00000088")
    frame:
        xalign 0.5
        yalign 0.5
        xsize 520
        padding (28, 24)
        background Solid("#1d2638")
        vbox:
            spacing 16
            text "SNS 消息" size 24 color "#7dd3fc"
            frame:
                padding (18, 14)
                background Solid("#2a3a58")
                vbox:
                    spacing 6
                    if spk:
                        text "[spk]" size 20 color "#ffd166"
                    text "[txt]" size 22 color "#ffffff"
            textbutton "继续" xalign 1.0 action Return()

label sns_show(spk="", txt=""):
    call screen sns_bubble_screen(spk, txt)
    return

screen cg_gallery_screen():
    tag menu
    modal True
    key "K_AC_BACK" action Return()
    add Solid("#0d111a")
    frame:
        xalign 0.5
        yalign 0.5
        xsize 1160
        ysize 660
        padding (24, 20)
        vbox:
            spacing 14
            hbox:
                xfill True
                text "CG 鉴赏（共 [len(gallery_thumbs)] 张）" size 28 color "#ffffff"
                textbutton "返回" xalign 1.0 action Return()
            viewport:
                scrollbars "vertical"
                mousewheel True
                ysize 540
                grid 5 17:
                    spacing 12
                    for thumb in gallery_thumbs:
                        $ full_name = thumb.replace("sam_", "")
                        $ full_bg = "images/bg " + full_name
                        button:
                            action SetVariable("gallery_selected", full_bg if renpy.loadable(full_bg) else ("images/gallery/" + thumb))
                            add ("images/gallery/" + thumb) xysize (200, 112)
                    for _pad in range(max(0, 85 - len(gallery_thumbs))):
                        null

    if gallery_selected:
        button:
            xfill True
            yfill True
            background Solid("#000000dd")
            action SetVariable("gallery_selected", None)
            add gallery_selected xalign 0.5 yalign 0.5 fit "contain"
