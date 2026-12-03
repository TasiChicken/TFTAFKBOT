from time import sleep
from APIHelper import LCUAPI, LocalhostAPI as Api
from datetime import datetime
import traceback
import winHelper

def write_error_log(error):
    print(error)
    with open('log.txt', 'a') as logFile:
        logFile.write(datetime.now().strftime("[%Y-%m-%d %H:%M:%S]"))
        logFile.write('\n')
        logFile.write(error)
        logFile.write('\n')

prev_summonerName = None
prev_jsonData = None
def waitUntilDead(liveAPI: Api):
    try:
        summonerName = liveAPI.send_request(Api.GET, '/liveclientdata/activeplayername').text.strip('"')
        sleep(1)

        while True:
            jsonData = liveAPI.send_request(method=Api.GET, cmd='/liveclientdata/playerlist').json()
            
            for entry in jsonData:
                if entry.get("summonerName") == summonerName and entry.get("isDead"):
                    return
            
            # wait for next detect
            print("waiting for dying")
            sleep(10)
    except Exception as e:
        write_error_log(f'{e}')

def main():
    while True:
        try:
            pt = winHelper.getPortAndToken()
            lcuAPI = LCUAPI(port=pt[0], token=pt[1])
            liveAPI = Api('2999')
            
            winHelper.mute_application(winHelper.RENDER_EXE)
            while True:
                lcuAPI.exit_match()
                
                lcuAPI.create_lobby(QUEUE_ID)
                lcuAPI.join_queue()
                lcuAPI.accept_match()
                
                print('Wait 15 min')
                winHelper.hide_window_for_sec(winHelper.GAME_WINDOW, 5)
                winHelper.hide_window_for_sec(winHelper.CLIENT_WINDOW)
                for i in range(900):
                    winHelper.mute_application(winHelper.GAME_EXE, 1, False)
                    winHelper.hide_window_for_sec(winHelper.GAME_WINDOW, 1)

                waitUntilDead(liveAPI)
        except KeyboardInterrupt:
            winHelper.show()
            exit()
        except:
            write_error_log(traceback.format_exc())
            winHelper.lanuchClient()

def get_queue_id():
    pt = winHelper.getPortAndToken()
    lcuAPI = LCUAPI(port=pt[0], token=pt[1])
    try:
        resp = lcuAPI.Api.send_request(Api.GET, '/lol-lobby/v2/lobby')
    except Exception as e:
        print(f"Error:{e!r}")
        return

    if resp.status_code != 200:
        print(f"Response:{resp.status_code} {resp.reason}")
        return

    data = resp.json()
    queue_id = data.get('gameConfig', {}).get('queueId')
    if queue_id is None:
        print("There are no queueId in response")
    else:
        print(f"queueId = {queue_id}")    
        return queue_id
    
    return None

QUEUE_ID = 1090
#QUEUE_ID = 6110
if __name__ == "__main__":
    #QUEUE_ID = get_queue_id()
    main()