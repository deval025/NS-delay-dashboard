#!/bin/bash

mkdir -p /home/deval/Desktop/Projects/NS\ delay\ dashboard/data/NS_disruptions_data

current_year=$(date +%Y)
for year in $(seq 2011 $current_year);
do
    wget -N -P /home/deval/Desktop/Projects/NS\ delay\ dashboard/data/NS_disruptions_data https://opendata.rijdendetreinen.nl/public/disruptions/disruptions-$year.csv
done