#!/usr/bin/bash

SERVER_PATH="$( cd -- "$(dirname "$0")" >/dev/null 2>&1 ; pwd -P )"
DJANGO_PATH=`dirname $SERVER_PATH`"/django" 

if [ $# -le 0 ]
then
	echo "Usage: ./run.sh [start|stop|restart] [live|test|summer|erich] -d"
	exit 1
fi

COMMAND=$1
PRODUCT=$2
DAEMON=$3

if [ $COMMAND == "start" ]; then
	pkill -f "push.py $PRODUCT"
elif [ $COMMAND == "stop" ]; then
	pkill -f "push.py $PRODUCT"
	exit
elif [ $COMMAND == "restart" ]; then
	pkill -f "push.py $PRODUCT"
else
	echo "Unsupported Command type."
	exit
fi

cd $SERVER_PATH

if [ ! -d 'log' ]; then
    mkdir "log"
fi

`which python3` ./push.py $PRODUCT "$SERVER_PATH" "$DAEMON"
