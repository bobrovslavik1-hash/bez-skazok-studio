#!/bin/bash
# build.sh программа папка_задания размер кадров имя
set -e
E="-vf scale=out_color_matrix=bt709:out_range=tv,format=yuv420p -c:v libx264 -preset veryfast -crf 17 -threads 1 -pix_fmt yuv420p -colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv"
part() { JOB=$2 $1 $4 $5 | ffmpeg -loglevel error -y -f rawvideo -pix_fmt rgb24 -s $3 -r 30 -i - $E out/tmp_$2_$6.mp4 && mv out/tmp_$2_$6.mp4 out/$2_$6.mp4; }
M=$(($4 * 47 / 100)); part $1 $2 $3 0 $M a & A=$!; part $1 $2 $3 $M $4 b & B=$!; wait $A; wait $B
printf "file $2_a.mp4\nfile $2_b.mp4\n" > out/$2.txt
ffmpeg -loglevel error -y -f concat -safe 0 -i out/$2.txt -i $2/sound.wav -map 0:v -map 1:a -c:v libx264 -preset veryfast -crf 21 -maxrate 14M -bufsize 20M -pix_fmt yuv420p -colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv -c:a aac -b:a 224k -shortest -movflags +faststart "out/tmp_f.mp4"; mv out/tmp_f.mp4 "out/$5"
