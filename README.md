# Neotrellis M4 MP3 Sound Board
I tried this original sound board project. you can see the original project here https://github.com/israelperez/heroquest The biggest issue i had is the 8mb storage limit. I saw there is mp3 support for circuit python.  https://learn.adafruit.com/circuitpython-essentials/circuitpython-mp3-audio
Mp3 files are 5x or more smaller that wav files. 

# NeoTrellis M4 Soundboard

![Photo of finished soundboard](https://raw.githubusercontent.com/israelperez/heroquest/main/soundboard/images/step-final-b.png)
## Overview

I’ve always wanted to make my games immersive in a way that allows most people to get into them and enjoy them. So, I decided to create a soundboard. In the past I used websites before using an app on my phone, and now I’ve finally created a standalone self-contained soundboard which can be used for anything really.

**Copyright Notice**
The audio samples here were gathered from various sources and have copyright. They have been edited, cleaned and mixed to create the samples used in this project. They are only intended for personal use under creative commons 4.0 (CC BY_NC 4.0) https://creativecommons.org/licenses/by-nc/4.0/

**you are free to:**

- Share: Copy and redistribute the material in any medium or format
- Adapt: Remix, transform, and build upon the material

**Under the following terms:**

- Attribution: You must give appropriate credit, provide a link to the license, and indicate if changes were made. You may do so in any reasonable manner, but not in any way that suggests the licensor endorses you or your use.
- NonCommercial: You may not use the material for commercial purposes.

## Parts needed

![NeoTrellis m4](https://raw.githubusercontent.com/israelperez/heroquest/main/soundboard/images/neotrellis-m4-4020.jpeg)

**NeoTrellis M4**

https://www.adafruit.com/product/4020

I bought mine from digikey. This kit includes the following parts:

- 1 x Adafruit NeoTrellis M4 Mainboard
- 1 x Adafruit NeoTrellis M4 Enclosure kit
- 2 x Silicone Elastomer 4x4 Button Keypad
- 1 x Little Rubber Bumper Feet (4 bumpers total)

Assembly of the NeoTrellis M4 Enclosure kit is pretty straight forward, just note the order of the acrylic panels is important. If you’re using the 3d printed mount then don’t use the screws on the side, we will use these to attach it to mount.
https://learn.adafruit.com/adafruit-neotrellis-m4/assembly

![usb speaker image](https://raw.githubusercontent.com/israelperez/heroquest/main/soundboard/images/usb-speakers.jpg)

**USB speaker**

This is the one I bought because it comes with volume control and the speakers have clips which make it easy to mount to something.

![Kenji power bank](https://raw.githubusercontent.com/israelperez/heroquest/main/soundboard/images/kenji-powerbank-10000mah.jpg)

**Power bank**

I bought the Kenji 10,000 mAh power bank. This project doesn’t require much power. this one was cheap and had dual usb outs and came with a usb to micro-usb to power the board. If you want to use it the same 3d printable frame you’ll need to make sure your power bank is smaller than 144mm (L) x 70mm (W) x 15mm (H). You could use sponge material to wedge for whichever one you use. Just make sure there is access to any on/off button, the usb ports and the recharge port.

**3D files for mounting frame**

You can download the files from
- https://www.printables.com/model/285417-soundboard
- https://www.thingiverse.com/thing:5538175

## Documentation and acknowledgements

### NeoTrellis M4

You can read https://learn.adafruit.com/adafruit-neotrellis-m4 for detailed information.
It can be overwhelming but it’s there in case you need it. For this project the steps are really minor

### Examples

I used the following projects as a basis

- https://learn.adafruit.com/neotrellis-dungeon-crawl-soundboard
- https://learn.adafruit.com/star-trek-sound-board-with-neotrellism4

## 1. Setting up the NeoTrellis

1.  Update to the latest bootloader
    https://learn.adafruit.com/adafruit-neotrellis-m4/update-the-uf2-bootloader
    1. Essentially this is downloading the UF2 file.
    2. Click the reset button on the back of the board once or twice depending on what’s already running on the board. You should see the NeoTrellis M4 come up as a new drive labelled **something...BOOT**
    3. Drag and drop the bootloader UF2 into the new drive
2.  Install the latest CircuitPython for NeoTrellis
    https://learn.adafruit.com/adafruit-neotrellis-m4/circuitpython
    1. Essentially this is downloading the UF2 file of CircuitPython that is specifically made for this board.
    2. Double click the reset button and a new drive will appear **something...BOOT**
    3. Drag and drop the circuit python UF2 into the new drive
3.  Add the latest versions of the libraries used in this project.
    https://github.com/adafruit/Adafruit_CircuitPython_Bundle/releases/
    You’ll need the libraries made for your version of CircuitPython: library files (.mpy) only load on the version they were made for. This repo has them ready:
    - **CircuitPython 10 or 11:** `soundboard/NeoTrellis M4/lib` (from the Adafruit bundle of Dec 2026).
    - **CircuitPython 8 or 9:** `soundboard/NeoTrellis M4/older-circuitpython/lib-8-9` (rename it to `lib` on the board).
    - **CircuitPython 7:** `soundboard/NeoTrellis M4/older-circuitpython/lib-7` (rename it to `lib` on the board).

    The builder app picks the right one for you: set **CircuitPython on your board** in its Options screen.

    For this project you will need the following files and paste them into the **/lib** folder:

    - adafruit_fancyled **(whole folder)**
    - adafruit_trellism4.mpy
    - neopixel.mpy
    - adafruit_matrixkeypad.mpy

### Quick and easy method

You can download the entire contents of
https://github.com/israelperez/heroquest/tree/main/soundboard/images/NeoTrellis%20M4
and paste it into the root directory of the NeoTrellis. Its `lib` folder is for CircuitPython 10 or 11; for older versions use the matching folder in `older-circuitpython` instead (and don't copy `older-circuitpython` itself to the board). It would still be worth while to read the rest of this guide incase you have problems or you want to make customisations. Make sure you understand the copyright and skip to section **5. Ready to use.**.

## 2. Prepare the Audio files

You can use up to 32 buttons plus 1 welcome sound, all as **MP3**. Every MP3 in **/samples** must be **22,050 Hz**.

- **CircuitPython 10 or newer:** mono MP3s play on both speakers, and mono files are half the size.
- **Older CircuitPython:** use stereo MP3s. Your version is in **boot_out.txt** on the CIRCUITPY drive.

A file in the wrong format won't crash the board. Its button blinks red at startup and the serial console says which file is wrong.

### Easy converter (Windows): drag and drop

1. Install ffmpeg once: open **Command Prompt** and run `winget install Gyan.FFmpeg`, then close the window.
2. Download **converter/make-board-ready.bat** from this repo.
3. Drag your MP3s (or WAVs, or other audio) onto **make-board-ready.bat**.
4. The converted copies land in a **board-ready** folder next to your files, with the same names. Copy them into **/samples** on the board.

For older CircuitPython, open the .bat in Notepad and change `CHANNELS=1` to `CHANNELS=2`.

### Or convert with Audacity

Set up once:
1. Open any MP3 in Audacity and choose **File > Export Audio**.
2. Pick **MP3**, set **Channels** to **Mono**, **Sample Rate** to **22050 Hz**, and quality to **128 kbps** (constant). Export it. Audacity remembers these settings.
3. Go to **Tools > Macro Manager** and press **New**. Name it **Soundboard**.
4. Press **Insert**, pick **Export as MP3**, then press **OK** and **Save**.

Each time: choose **Tools > Apply Macro > Soundboard**, pick **Files...**, and select your MP3s. The copies go into a **macro-output** folder next to them.

## 3. Programming the Audio Samples

### Welcome and intro

If you want an intro sound, put **welcome.mp3** in the root directory. Any MP3 format works for this one. While it plays, the board runs its welcome light show (see **Lights** below). Press any button to skip the intro: the sound and the lights stop, and that press doesn't play its button. Without welcome.mp3 the light show still runs for about 5 seconds at power-on (set **WELCOME_SHOW = False** to switch it off).

### Soundboard builder app (easiest)

Ed's builder app on hal9000 (http://192.168.1.111:8810, or https://soundboard.tailf9328.ts.net on Tailscale) sets up every button, color, volume and option on screen, plays the board in the browser, prints true-size labels, and makes one zip to copy onto CIRCUITPY. The zip holds **soundboard.json**, which the board reads first. Without soundboard.json the board uses the file names below, then soundboard.txt. See **builder/README.md**.

### Changing a sound (easy way)

Name each MP3 in **/samples** with its button number first, **01** to **32**. Button 01 is top left, then left to right, top row first (row 2 starts at 09).

- **Change a sound:** delete the old file for that button and copy in the new one with the same number, like **05 dragon roar.mp3**.
- **Button color:** put a color name in the name, like **05 RED dragon roar.mp3**. Without one, effects are orange and music is purple. Colors are listed in **color_names.py**.
- **Music:** put **bgm_** in the name, like **29 bgm_tavern loop.mp3**. Add the word **loop** to repeat it. Music fades in, fades out when stopped, and crossfades when you switch.
- **Music playlist:** give a music button several files with no **loop** in their names, like **28 bgm_battle 1.mp3**, **28 bgm_battle 2.mp3**. They play one after another in shuffled order until you press the button again.
- **Random variety:** give several files the same number, like **05 roar 1.mp3**, **05 roar 2.mp3**, **05 roar 3.mp3**. Each press plays a different one.
- **Button volume:** add **vol** and a number from 0 to 100, like **29 bgm_storm loop vol80.mp3**. That button always plays at that volume.
- **Scenes:** one button that starts up to 3 sounds at once, each with its own volume and loop setting. See below.
- **Stop-all button:** make an empty text file named with a number and the word stop, like **32 stop.txt**. Pressing it fades out everything.
- **Volume buttons:** empty text files **30 volup.txt** and **29 voldown.txt** (any numbers) make the **last sound you pressed** louder or quieter, 10% a press (the button flashes white). The board remembers it, even after power off (it's kept in the board's own memory, not a file). Put a different sound on that button, or change its volume in the app, and the remembered one is dropped. For overall volume, use your speaker's knob.
- **Bank button:** an empty text file like **25 bank.txt** switches between sound banks. See below.
- **No fade:** put **nofade** in a music or effect name, like **29 bgm_drums loop nofade.mp3**. That button starts and stops at once instead of fading. Put **fade** in the name to make a button fade when fades are switched off for the rest (**FADES = False**).
- **Modes:** in the app each music or effect button has a Mode: Click start / click stop, Loop, Hold to play, Instant play or Playlist. Click start / click stop, Instant play and Playlist can also tick **Add hold to loop**: hold the button and it keeps repeating (a playlist goes round the whole list) until you tap it. Hold to play keeps playing while you hold; with several sounds you choose **Next sound** or **Same sound again**. In file names: **toggle**, **instant**, **holdloop** / **noholdloop**, **holdnext** / **holdsame**.
- **Fade in / fade out on their own:** **fadein** / **nofadein** sets only the start, **fadeout** / **nofadeout** only the end, like **12 bell fadein nofadeout.mp3**. In the app these are two tick boxes on each button.
- **How a button plays:** put **once**, **loop** or **playlist** in the name. **once** plays one sound and stops, **loop** repeats it until you press again (works on effects too), **playlist** plays all the button's files one after another, like **12 bgm_road playlist 1.mp3**, **12 bgm_road playlist 2.mp3**.
- **Order:** a button with several files picks a random one each press (never the same twice running). Put **inorder** in the name to go top to bottom instead, or **random** to keep it random when **SHUFFLE = False**.
- **Press again:** pressing a playing effect starts it over, and pressing playing music stops it. Put **restart** in a music name to make each press start it over, or **norestart** in an effect name to make a second press stop it.
- **Hold to play:** put **hold** in an effect's name, like **06 growl hold.mp3**. It plays (and repeats) only while you hold the button and fades out when you let go. These buttons don't use the hold-to-loop trick below.
- **Push-to-duck:** an empty text file like **27 duck.txt** makes a button that drops all sounds low while you hold it, so you can talk at the table. Let go and they come back. **TALK_SHARE** in the settings sets how low.

#### Scenes

Make a text file in **/samples** named with a button number and the word scene, like **31 scene tavern.txt**. Put one line per sound, up to 3 lines:

```
29 bgm_tavern loop.mp3, 60, loop
crowd chatter.mp3, 40, loop
door creak.mp3, 90, once
```

Each line is: the MP3's file name in **/samples**, its volume from 0 to 100, then **loop**, **once**, or **random** with a time range in seconds. A line like **thunder.mp3, 80, random 20-60** plays thunder every 20 to 60 seconds while the scene is on. Only 3 sounds play at once, so a scene with random sounds should have 2 or fewer other sounds. Add as many random sounds as you like: **random sounds with the same time range are one group that works like one button pressed again and again**. When its time comes, one of them plays, going through all of them in a random order and never the same one twice in a row. Different time ranges are separate groups, each with its own timing. If every voice is busy, a group waits its turn. The files don't need a button number, so sounds used only in scenes can have plain names.

Pressing a scene button fades out whatever is playing and fades the scene's sounds in. Press it again, or the stop-all button, to fade the scene out. You can still play effects over a scene. Scene buttons are green unless the name has a color word.

#### Sound banks

Banks give you up to 3 sets of 32 sounds. Make folders **/samples/bank1**, **/samples/bank2** and **/samples/bank3**, and put numbered files in each the same way. Files right in **/samples** (like the stop, volume and bank buttons) show in every bank, unless a bank has its own file for that number.

Press the bank button to move to the next bank. Its light shows which bank you're on: green for bank 1, blue for bank 2, pink for bank 3. Sounds that are playing keep playing when you switch.

#### Lights

The NeoTrellis M4 can't read battery level when it runs on a USB power bank, so there's no low-battery light. Most power banks just switch off when empty.

Playing buttons gently pulse.

**Light shows.** The board has two light shows that cycle through these effects, about 8 seconds each: **swirl**, **rainbow**, **sparkle**, **wipe** (colors sweep across) and **breathe** (the whole board glows up and down).

- **Welcome show:** at power-on, while welcome.mp3 plays (about 5 seconds without one). Any press skips it and plays nothing.
- **Idle show:** after 10 minutes with no presses, and only while nothing is playing (no sound, no scene), the board starts its idle show. Press any button and the show stops and that button does its normal job. If a sound starts by itself, the show stops too. The idle show only runs while the board is quiet, so it can't make sounds stutter.
- With the idle show off, the board dims its lights after 10 minutes instead, and any press brings them back.

Change these in the settings at the top of **code.py**: **WELCOME_SHOW**, **IDLE_SHOW**, **SHOW_EFFECTS** (remove effects you don't want), **IDLE_MINUTES**, **PULSE**. The show colors are **INTRO_SWIRL**. In the builder app they're all under **Options → Lights**.

The board restarts by itself when you copy files to it, so new sounds work right away. Once any file starts with a number, **soundboard.txt** is ignored. If no file does, the board uses **soundboard.txt** as below.

### Samples

This project uses the file **soundboard.txt**. This file should be in the root directory of the NeoTrellis. The file defines what sound files are available, which button on the NeoTrellis is used and the chosen colour of that button. All audio files should be in the **/samples** folder.

Each line is made up of a filename and a colour, separated by a comma. Colour names correspond to those in the **color_names.py** file.

The first line defined the sample used for the top left button. The next line defines the button to the right unless there are no more on the current row in which case it will be defined the first button of a new line. Blank lines and comments (lines starting with # are ignored. Spaces around the separating commas are also ignored. If the file can’t be found it will be replaced with a pass value

#### Keywords for filenames

**pass** : if the line has the "pass" value, this button will have no sound and will be button will be black.

**bgm_** : if the filename starts with "bgm_" then the sample is played a different layer, the background layer, and won’t be interrupted by other sound effects - only another file starting with "bgm_" will interrupt playback. Example: bgm_mission__complete.wav

**loop** : (only applies to files with files that start with "bgm_") By adding "loop" to the end of a filename, the soundboard will loop the playback of the sample. Examples: bgm_ambience-loop.wav, bgm_combat_loop.wav, bgm_combat-bossloop.wav

#### soundboard.txt

```sh
cannon_hit.mp3, RED
sea_monster_1.mp3, AQUA
sea_monster_5.mp3, AQUA
pass
pass
pass
pass
pass

cannon_miss.mp3, RED
sea_monster_2.mp3, AQUA
combat_death_male.mp3, ORANGE
pass
pass
pass
pass
pass

distant_cannon_blast_hit.mp3, RED
sea_monster_3.mp3, AQUA
combat_death_female.mp3, ORANGE
pass
pass
pass
pass
pass

distant_cannon_blast_miss.mp3, RED
sea_monster_4.mp3, AQUA
combat_death_monster.mp3, ORANGE
bgm_tavern-loop.mp3, PURPLE
bgm_ship-loop.mp3, PURPLE
bgm_ship storm-loop.mp3, PURPLE
bgm_calm_sea_sailing-loop.mp3, PURPLE
bgm_market-loop.mp3, PURPLE
```

With the above **soundboard.txt**, you will get the following layout 

![sample layout on soundboard](https://raw.githubusercontent.com/israelperez/heroquest/main/soundboard/images/sample-layout.png)

#### color_names.py

I’ve created and tested my own colour values, the ones it had predefined weren’t well defined or looked so similar that you couldn't tell they were different colours.

```sh
RED = 0xff0000
ORANGE = 0xd03100
YELLOW = 0xffff00
GREEN = 0x00ff00
AQUA = 0x00e022
TEAL = 0x00b04f
SKY = 0x008080
BLUE = 0x0000ff
PURPLE = 0x4000c0
LILAC = 0x710090
PINK = 0xb80047
CHERRY = 0xe80017
WHITE = 0xFFFFFF
BLACK = 0x000000
```

## 4. Soundboard code

**code.py** is the brains of the soundboard. The section at the top marked **SETTINGS YOU CAN CHANGE** has every setting you can edit, each with a note on what it does and values to try: volumes, how far music dips, fade speed, how many effects play at once, hold time, lights, colors and bank colors.

## 5. Ready to use

Your soundboard is now ready to use. It has two ways to stack sounds, set by **PLAY_MODE** in **code.py** (or **Options → How sounds play** in the builder app):

- **Layer (the default):** every button, music or effect, plays on top of whatever is already playing, up to 3 sounds at once. When all 3 are playing, the one that started first fades out quickly and the new one takes its place. Press a music button again to fade it out.
- **Classic:** one music at a time. Pressing a different music button fades one into the next. Two effects can play at once over the music, and a third replaces the oldest.

Scenes replace everything in both modes.

- **Music buttons:** press to start, press again to fade it out.
- **Effect buttons:** tap to play. The music dips while an effect plays.
- **Fades:** **FADES** in code.py (or **Options → Fades**) is the default for every button. Each music or effect button can switch it off or on for itself: in the builder app, music buttons have a **Fade in / out** tick box and effect buttons a **Fade out when stopped** tick box; in file names, use the words **nofade** or **fade**. A button without fades starts and stops instantly. Effects always start at once, so for them the setting is only about fading out when they're stopped or make room for another sound.
- **Loop an effect:** hold its button for a moment. It turns yellow and repeats. Tap it again to stop. Looping effects don't dip the music.
- A button turns white while its sound plays.

## 6. 3D Printing and Assembling the portable solution

I have designed this mounting frame that neatly packages all the parts of this project. You do not need it to enjoy the soundboard but its saves room and mess on a table top.

You will need:
- All parts 3d printed. Make sure you test fit the parts before you begin assmebly. Ensure the tabs fit correctly, you may need to remove material from the tabs due to elephants’ foot or inaccuracies in your printer.
- 8x M3x6mm screws
- 2x M3x16mm screws.
- Zip ties no wider than 4mm.
Once you print all the parts, test fit the parts, you may need to remove material from the tabs due to elephants’ foot or inaccuracies in your printer.

Assemble in the following order.

1. Combine the **speaker mount** to the **battery mount** with 2x M3x6mm screws.

    ![assembly step 1](https://raw.githubusercontent.com/israelperez/heroquest/main/soundboard/images/step-01.png)

2. Now combine **side B** using another 2x M3x6mm screws.

    ![assembly step 2](https://raw.githubusercontent.com/israelperez/heroquest/main/soundboard/images/step-02.png)

3. Now add the part **cable tidy** with 1x M3x6mm screw. 

    ![assembly step 3](https://raw.githubusercontent.com/israelperez/heroquest/main/soundboard/images/step-03.png)

4. Attach the speakers and start wiring, use the protrusions and wrap the wires. leave enough slack to be able to remove the speakers if need be. Once all the wiring is done slide in the power bank.

    ![assembly step 4a](https://raw.githubusercontent.com/israelperez/heroquest/main/soundboard/images/step-04a-a.png)
    ![assembly step 4a photo](https://raw.githubusercontent.com/israelperez/heroquest/main/soundboard/images/step-04a-b.png)

    The part **side B** has a part where you you need to use zip ties to attach the volume control. Ensure the volume dial is facing upwards. Continue to wrap the cable using zip ties as need be. Leave enough slack on the other end to be able to plug the cables into the device and power bank.

    ![assembly step 4b](https://raw.githubusercontent.com/israelperez/heroquest/main/soundboard/images/step-04b-a.png)
    ![assembly step 4b photo](https://raw.githubusercontent.com/israelperez/heroquest/main/soundboard/images/step-04b-b.png)

5. Remove the speakers so you can attach **side A** with 2 more M3x6mm screws.

    ![assembly step 5](https://raw.githubusercontent.com/israelperez/heroquest/main/soundboard/images/step-05.png)

6. Now its time to prepare the NeoTrellis. If you fully assembled the NeoTrellis M4 Enclosure kit, remove the 2 black M3x12mm screws on the sides. Use these holes and the 2x M3x16mm screws to attach it to the **M4 mount**. There is also a hole for a zip tie so you can pass the 3.5mm audio jack and micro usb through. I didn’t tighten it but kept it as a loose loop. Made it easier to pass the audio cable and micro usb cable.

    ![assembly step 6](https://raw.githubusercontent.com/israelperez/heroquest/main/soundboard/images/step-06a.png)
    ![assembly step 6 photo](https://raw.githubusercontent.com/israelperez/heroquest/main/soundboard/images/step-06b.png)

7. Finally push the **M4 mount** with the NeoTrellis into the sides and into the tab holes. Make sure its the right way up, with the ports facing the speaker. Reattach the speakers.

    ![assembly step 7](https://raw.githubusercontent.com/israelperez/heroquest/main/soundboard/images/step-07.png)

8. All done!

    ![assembly step final](https://raw.githubusercontent.com/israelperez/heroquest/main/soundboard/images/step-final.png)
