#!/bin/bash
# build.sh — собрать ролик: две половины параллельно, звук, один MP4
set -e
E="-vf scale=out_color_matrix=bt709:out_range=tv,format=yuv420p -c:v libx264 -preset medium -crf 17 -threads 1 -pix_fmt yuv420p -colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv"
part() { ./reel $1 $2 | ffmpeg -loglevel error -y -f rawvideo -pix_fmt rgb24 -s 1080x1920 -r 30 -i - $E out/tmp_$3.mp4 && mv out/tmp_$3.mp4 out/part_$3.mp4; }
part 0 252 a & A=$!
part 252 480 b & B=$!
wait $A; wait $B
printf "file part_a.mp4\nfile part_b.mp4\n" > out/list.txt
ffmpeg -loglevel error -y -f concat -safe 0 -i out/list.txt -i out/sound.wav -map 0:v -map 1:a -c:v copy -c:a aac -b:a 256k -shortest -movflags +faststart -metadata title="Без сказок — проба: всё нарисовано кодом" out/reel_tmp.mp4
mv out/reel_tmp.mp4 "out/Ролик из кода.mp4"
